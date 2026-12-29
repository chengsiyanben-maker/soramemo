import Foundation
import EventKit
import Capacitor

// iPhone のカレンダーから便の予定を読む（12/26 カレンダーから取り込む）。読むだけで、書かない・送らない。
//   便らしい予定（便名の形・「便」「フライト」など）だけを web に渡し、ほかの予定は渡さない。便名と区間の読み取りは src/index.html の calParse
//   read({ from, to })（ミリ秒）→ { calendars: [{ id, title }], events: [{ title, location, notes, start, end, allDay, day, days, cal }] }
//   許可がないときは DENIED。許可を聞くのは、本人がボタンを押して read が呼ばれたときだけ
@objc(SoraCalendarPlugin)
public class SoraCalendarPlugin: CAPPlugin, CAPBridgedPlugin {
    public let identifier = "SoraCalendarPlugin"
    public let jsName = "SoraCalendar"
    public let pluginMethods: [CAPPluginMethod] = [
        CAPPluginMethod(name: "read", returnType: CAPPluginReturnPromise)
    ]
    private let store = EKEventStore()
    private let queue = DispatchQueue(label: "jp.soramemo.calendar", qos: .userInitiated)
    // 粗いふるい。全角の英数字もあるので、半角にそろえてから見る
    private static let hint = try? NSRegularExpression(pattern: "(?<![A-Za-z0-9])[A-Z0-9]{2,3}[ \\-]?[0-9]{1,4}(?![0-9])|便|搭乗|フライト|航空|空港|flight|boarding|✈|🛫|🛬", options: [.caseInsensitive])

    @objc func read(_ call: CAPPluginCall) {
        guard let from = call.getDouble("from"), let to = call.getDouble("to"), to > from else {
            call.reject("from と to が必要です", "BAD_RANGE")
            return
        }
        let done: (Bool, Error?) -> Void = { [weak self] ok, _ in
            guard let self = self else { return }
            guard ok else {
                call.reject("カレンダーの許可がありません", "DENIED")
                return
            }
            self.queue.async { self.collect(call, Date(timeIntervalSince1970: from / 1000), Date(timeIntervalSince1970: to / 1000)) }
        }
        if #available(iOS 17.0, *) {
            store.requestFullAccessToEvents(completion: done)
        } else {
            store.requestAccess(to: .event, completion: done)
        }
    }

    private func collect(_ call: CAPPluginCall, _ from: Date, _ to: Date) {
        let cal = Calendar.current
        let ymd = DateFormatter()
        ymd.calendar = Calendar(identifier: .gregorian)
        ymd.locale = Locale(identifier: "en_US_POSIX")
        ymd.dateFormat = "yyyy-MM-dd"
        let calendars = store.calendars(for: .event).filter { $0.type != .birthday }
        var out: [[String: Any]] = []
        var seen = Set<String>()
        // EventKit は一度に4年分までしか返さないので、1年ずつ読む
        var a = from
        while a < to && !calendars.isEmpty {
            let b = min(cal.date(byAdding: .year, value: 1, to: a) ?? to, to)
            for e in store.events(matching: store.predicateForEvents(withStart: a, end: b, calendars: calendars)) {
                guard e.status != .canceled, let start = e.startDate, let end = e.endDate else { continue }
                let title = e.title ?? "", place = e.location ?? "", notes = String((e.notes ?? "").prefix(4000))
                guard flightLike(title) || flightLike(place) || flightLike(notes) else { continue }
                let key = "\(e.calendarItemIdentifier)|\(start.timeIntervalSince1970)"
                guard seen.insert(key).inserted else { continue }   // 年の境をまたぐ予定
                var x: [String: Any] = [
                    "title": title, "location": place, "notes": notes, "cal": e.calendar?.calendarIdentifier ?? "",
                    "start": start.timeIntervalSince1970 * 1000, "end": end.timeIntervalSince1970 * 1000, "allDay": e.isAllDay
                ]
                if e.isAllDay {   // 終日の予定は時刻に意味がないので、日付と日数で渡す
                    let last = max(start, end.addingTimeInterval(-1))
                    x["day"] = ymd.string(from: start)
                    x["days"] = (cal.dateComponents([.day], from: cal.startOfDay(for: start), to: cal.startOfDay(for: last)).day ?? 0) + 1
                }
                out.append(x)
            }
            a = b
        }
        call.resolve(["events": out, "calendars": calendars.map { ["id": $0.calendarIdentifier, "title": $0.title] }])
    }

    private func flightLike(_ s: String) -> Bool {
        guard !s.isEmpty, let re = SoraCalendarPlugin.hint else { return false }
        let t = s.applyingTransform(.fullwidthToHalfwidth, reverse: false) ?? s
        return re.firstMatch(in: t, range: NSRange(t.startIndex..., in: t)) != nil
    }
}
