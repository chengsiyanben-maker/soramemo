import UIKit
import Capacitor
import AuthenticationServices
import CoreLocation
import StoreKit
import Photos
import Security

class SceneDelegate: UIResponder, UIWindowSceneDelegate {
    var window: UIWindow?

    func scene(_ scene: UIScene, willConnectTo session: UISceneSession, options connectionOptions: UIScene.ConnectionOptions) {
        guard let windowScene = scene as? UIWindowScene else { return }

        window = UIWindow(windowScene: windowScene)
        window?.rootViewController = AppViewController()
        window?.makeKeyAndVisible()

        SceneDelegateProxy.shared.scene(scene, willConnectTo: session, options: connectionOptions)
    }

    func scene(_ scene: UIScene, openURLContexts URLContexts: Set<UIOpenURLContext>) {
        SceneDelegateProxy.shared.scene(scene, openURLContexts: URLContexts)
    }

    func scene(_ scene: UIScene, continue userActivity: NSUserActivity) {
        SceneDelegateProxy.shared.scene(scene, continue: userActivity)
    }
}

// アプリの中だけの部品を登録する入れ物（12/10 1.0.1 Apple でサインイン）
class AppViewController: CAPBridgeViewController {
    override open func capacitorDidLoad() {
        bridge?.registerPluginInstance(AppleSignInPlugin())
        bridge?.registerPluginInstance(FlightLogPlugin())
        bridge?.registerPluginInstance(StoreReviewPlugin())
        bridge?.registerPluginInstance(SoraDevicePlugin())
    }

    // 起動の絵（12/24 本人「B 夜明けの空」「動かしてほしい」）。LaunchScreen の静止画と同じ絵を web の上に重ね、飛行機を動かす。
    //   わざと待たせない：web から SoraDevice.ready() が来たらすぐ外す。合図が来なくても 6 秒で外す
    private var sky: SkyLaunchView?

    override open func viewDidLoad() {
        super.viewDidLoad()
        let v = SkyLaunchView(frame: view.bounds)
        v.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        view.addSubview(v)
        sky = v
        setNeedsStatusBarAppearanceUpdate()
        DispatchQueue.main.asyncAfter(deadline: .now() + 6) { [weak self] in self?.endSky() }
    }

    func endSky() {
        guard let v = sky else { return }
        sky = nil
        v.leave()
        setNeedsStatusBarAppearanceUpdate()
    }

    // 絵が出ているあいだは、時計などを白にする（上が紺のため）。Info.plist の UIStatusBarStyle（白）は LaunchScreen の間だけのもの
    override open var preferredStatusBarStyle: UIStatusBarStyle {
        return sky == nil ? .default : .lightContent
    }
}

// 夜明けの空の動く絵。座標は 844×844 の正方形（tools/sky_launch.mjs の絵と同じ）で、画面いっぱいに広げて真ん中を見せる（LaunchScreen の scaleAspectFill と同じ）
//   SkyBase＝飛行機のない絵。飛行機だけを Core Animation で動かす（web の読み込みで手がふさがっていても、なめらかに動く）
final class SkyLaunchView: UIView {
    private static let side: CGFloat = 844
    private let stage = CALayer()
    private let plane = CAShapeLayer()

    override init(frame: CGRect) {
        super.init(frame: frame)
        isUserInteractionEnabled = false   // 下のボタンは、消えていくあいだも押せる
        isAccessibilityElement = false
        clipsToBounds = true
        backgroundColor = UIColor(red: 20 / 255, green: 38 / 255, blue: 79 / 255, alpha: 1)
        let side = SkyLaunchView.side
        stage.bounds = CGRect(x: 0, y: 0, width: side, height: side)
        stage.contents = UIImage(named: "SkyBase")?.cgImage
        stage.contentsGravity = .resizeAspectFill
        layer.addSublayer(stage)
        plane.path = SkyLaunchView.planePath()
        plane.fillColor = UIColor.white.cgColor
        plane.position = SkyLaunchView.start
        stage.addSublayer(plane)
        if UIAccessibility.isReduceMotionEnabled {
            plane.setAffineTransform(CGAffineTransform(rotationAngle: SkyLaunchView.startAngle))   // 動きを減らす設定では、静止画のまま
        } else {
            fly()   // 向きは道すじに合わせて付く
        }
    }

    required init?(coder: NSCoder) { fatalError("init(coder:) は使わない") }

    override func layoutSubviews() {
        super.layoutSubviews()
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        let k = max(bounds.width, bounds.height) / SkyLaunchView.side
        stage.position = CGPoint(x: bounds.midX, y: bounds.midY)
        stage.setAffineTransform(CGAffineTransform(scaleX: k, y: k))
        CATransaction.commit()
    }

    // 静止画の場所から右上へ。画面の外へ出たら、左下からもう一度
    private func fly() {
        let first = CAKeyframeAnimation(keyPath: "position")
        first.path = SkyLaunchView.route(fromLeft: false)
        first.duration = 3.4
        first.calculationMode = .paced
        first.rotationMode = .rotateAuto
        first.fillMode = .forwards
        first.isRemovedOnCompletion = false
        plane.add(first, forKey: "first")
        let again = CAKeyframeAnimation(keyPath: "position")
        again.path = SkyLaunchView.route(fromLeft: true)
        again.beginTime = CACurrentMediaTime() + 3.4
        again.duration = 5.2
        again.calculationMode = .paced
        again.rotationMode = .rotateAuto
        again.repeatCount = .infinity
        plane.add(again, forKey: "again")
    }

    // すっと消える（0.45 秒）。飛行機は飛びながら消える
    func leave() {
        UIView.animate(withDuration: 0.45, delay: 0, options: [.curveEaseOut, .allowUserInteraction], animations: { self.alpha = 0 }, completion: { _ in self.removeFromSuperview() })
    }

    // ---- 絵の形（tools/sky_launch.mjs と同じ数） ----
    private static let start = CGPoint(x: 267.19, y: 405.34)
    private static let startAngle: CGFloat = -0.7370

    private static func route(fromLeft: Bool) -> CGPath {
        let p = CGMutablePath()
        if fromLeft {
            p.move(to: CGPoint(x: -40, y: 800))
            p.addCurve(to: CGPoint(x: 207, y: 470), control1: CGPoint(x: 60, y: 700), control2: CGPoint(x: 152, y: 540))
            p.addCurve(to: CGPoint(x: 637, y: 250), control1: CGPoint(x: 317, y: 330), control2: CGPoint(x: 477, y: 270))
        } else {
            p.move(to: start)
            p.addCurve(to: CGPoint(x: 637, y: 250), control1: CGPoint(x: 371.40, y: 310.76), control2: CGPoint(x: 504.20, y: 266.60))
        }
        p.addCurve(to: CGPoint(x: 900, y: 236), control1: CGPoint(x: 717, y: 240), control2: CGPoint(x: 800, y: 236))
        return p
    }

    // 機首が +x を向く形（アイコンの飛行機を 21 度戻したもの）
    private static func planePath() -> CGPath {
        let p = CGMutablePath()
        p.addLines(between: [CGPoint(x: -31.62, y: -5.90), CGPoint(x: 28.80, y: -5.90), CGPoint(x: 2.56, y: 21.31), CGPoint(x: -1.51, y: 3.94)])
        p.closeSubpath()
        return p
    }
}

// 評価のお願い（12/22）。Apple の標準の窓を頼むだけ（審査 5.6.1）。頼む時機は web の側（src/index.html の rvArm）が決める。
//   本当に出すかは iOS が決め、出たかどうかは分からない。TestFlight では出ない
@objc(StoreReviewPlugin)
public class StoreReviewPlugin: CAPPlugin, CAPBridgedPlugin {
    public let identifier = "StoreReviewPlugin"
    public let jsName = "StoreReview"
    public let pluginMethods: [CAPPluginMethod] = [
        CAPPluginMethod(name: "request", returnType: CAPPluginReturnPromise)
    ]

    @objc func request(_ call: CAPPluginCall) {
        Task { @MainActor in
            guard let scene = self.bridge?.webView?.window?.windowScene, scene.activationState == .foregroundActive else {
                call.reject("画面が前に出ていません", "NO_SCENE")
                return
            }
            if #available(iOS 16.0, *) {
                AppStore.requestReview(in: scene)
            } else {
                SKStoreReviewController.requestReview(in: scene)
            }
            call.resolve()
        }
    }
}

// Apple でサインイン（12/10 1.0.1・本人「Appleでサインインも1.0.1に」）。
//   web の側（src/index.html の auApple）から AppleSignIn.authorize({ nonce }) で呼ぶ。nonce は使い捨ての値の SHA-256（16進）
//   返すもの：idToken（Supabase の signInWithIdToken に渡す）・authorizationCode（退会のときに Apple との連携を解くため、サーバーで引き換える）
//   取り消したときは code "CANCELED" で断る（web の側は何も言わない）
@objc(AppleSignInPlugin)
public class AppleSignInPlugin: CAPPlugin, CAPBridgedPlugin, ASAuthorizationControllerDelegate, ASAuthorizationControllerPresentationContextProviding {
    public let identifier = "AppleSignInPlugin"
    public let jsName = "AppleSignIn"
    public let pluginMethods: [CAPPluginMethod] = [
        CAPPluginMethod(name: "authorize", returnType: CAPPluginReturnPromise)
    ]
    private var pending: CAPPluginCall?

    @objc func authorize(_ call: CAPPluginCall) {
        let nonce = call.getString("nonce") ?? ""
        DispatchQueue.main.async {
            if let old = self.pending { old.reject("別のサインインが始まりました", "CANCELED") }
            self.pending = call
            let req = ASAuthorizationAppleIDProvider().createRequest()
            req.requestedScopes = [.email]
            if !nonce.isEmpty { req.nonce = nonce }
            let ctl = ASAuthorizationController(authorizationRequests: [req])
            ctl.delegate = self
            ctl.presentationContextProvider = self
            ctl.performRequests()
        }
    }

    public func presentationAnchor(for controller: ASAuthorizationController) -> ASPresentationAnchor {
        return bridge?.webView?.window ?? ASPresentationAnchor()
    }

    public func authorizationController(controller: ASAuthorizationController, didCompleteWithAuthorization authorization: ASAuthorization) {
        guard let call = pending else { return }
        pending = nil
        guard let cred = authorization.credential as? ASAuthorizationAppleIDCredential,
              let data = cred.identityToken, let idToken = String(data: data, encoding: .utf8) else {
            call.reject("Apple から確認の印を受け取れませんでした", "NO_TOKEN")
            return
        }
        let code = cred.authorizationCode.flatMap { String(data: $0, encoding: .utf8) } ?? ""
        call.resolve(["idToken": idToken, "authorizationCode": code])
    }

    public func authorizationController(controller: ASAuthorizationController, didCompleteWithError error: Error) {
        guard let call = pending else { return }
        pending = nil
        if let e = error as? ASAuthorizationError, e.code == .canceled {
            call.reject("取り消しました", "CANCELED")
        } else {
            call.reject(error.localizedDescription, "FAILED")
        }
    }
}

// フライトログの位置の記録（12/20 機内で離陸のころに記録が止まった件）。
//   画面が消えると web の側（JavaScript）は止まるので、位置はこちらでためておき、web の側が take() で受け取ってログに入れる。
//   iOS 17 からは CLBackgroundActivitySession を持っている間、「使用中のみ」の許可のままでも裏で位置が届き続ける。
//   activityType は .airborne（飛行機）。ためた点は UserDefaults にも残すので、アプリが閉じられても次に開いたとき受け取れる。
//   start({ fresh:true }) で前の残りを捨てて始める。stop() は読むのをやめるだけ（残りは次の take で渡す）。
//   12/20 CTS→HND で位置が8分・12分 途切れた：画面が消えると web の側の機内 Wi‑Fi の読み取り（15秒おき）も止まっていた。
//   start({ wifi:URL }) で、GPS の良い値が20秒来ない間はこちらで機内 Wi‑Fi の飛行データを読み、{ t, w:{…} } としてためる（読み解きは web の側の ifwParse）。
//   12/23 JAL の 737 は別の会社（Intelsat）の機内 Wi‑Fi だった：start({ wifis:[URL, …] }) で順に試し、読めた方を次からも先に読む。
//   Intelsat の応答には端末の IP アドレスや MAC アドレスも入るので、下の intelsatKeys の値と「項目の名前」だけを渡し、ほかは捨てる。
@objc(FlightLogPlugin)
public class FlightLogPlugin: CAPPlugin, CAPBridgedPlugin, CLLocationManagerDelegate {
    public let identifier = "FlightLogPlugin"
    public let jsName = "FlightLog"
    public let pluginMethods: [CAPPluginMethod] = [
        CAPPluginMethod(name: "start", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "stop", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "take", returnType: CAPPluginReturnPromise)
    ]
    private static let key = "soramemo.flightlog.buf"
    private static let maxPoints = 20000
    private var manager: CLLocationManager?
    private var session: AnyObject?
    private var buf: [[String: Any]] = []
    private var savedAt = Date.distantPast
    private var running = false
    private var lastFix = Date.distantPast
    private var wifiURLs: [URL] = []
    private var wifiAt = 0
    private var wifiErr: [String: String] = [:]      // 会社ごとの、最後に web の側へ知らせたエラー（同じものは繰り返さない）
    private var wifiKeysSent = false
    private static let intelsatKeys: Set<String> = [
        "latitude", "longitude", "altitude", "hspeed", "utcTime", "tailNumber", "flightNumberInfo",
        "aboveSeaLevel", "aboveGndLevel", "horizontalVelocity", "flightPhase", "systemType"
    ]
    private var wifiTimer: Timer?
    private var wifiBusy = false
    private var wifiNext = Date.distantPast
    private var wifiFails = 0

    override public func load() {
        buf = (UserDefaults.standard.array(forKey: FlightLogPlugin.key) as? [[String: Any]]) ?? []
    }

    private func save() {
        savedAt = Date()
        UserDefaults.standard.set(buf, forKey: FlightLogPlugin.key)
    }

    @objc func start(_ call: CAPPluginCall) {
        let fresh = call.getBool("fresh") ?? false
        DispatchQueue.main.async {
            let m = self.manager ?? CLLocationManager()
            let st = m.authorizationStatus
            if st == .denied || st == .restricted {
                call.reject("位置の利用が許可されていません", "NOT_AUTHORIZED")
                return
            }
            if fresh { self.buf = []; self.save() }
            m.delegate = self
            m.desiredAccuracy = kCLLocationAccuracyBestForNavigation
            m.distanceFilter = kCLDistanceFilterNone
            m.activityType = .airborne
            m.pausesLocationUpdatesAutomatically = false
            m.allowsBackgroundLocationUpdates = true
            m.showsBackgroundLocationIndicator = true
            self.manager = m
            if st == .notDetermined { m.requestWhenInUseAuthorization() }
            if #available(iOS 17.0, *) {
                (self.session as? CLBackgroundActivitySession)?.invalidate()
                self.session = CLBackgroundActivitySession()
            }
            self.running = true
            m.stopUpdatingLocation()
            m.startUpdatingLocation()
            let list = (call.getArray("wifis") ?? []).compactMap { $0 as? String }
            self.wifiURLs = (list.isEmpty ? [call.getString("wifi")].compactMap { $0 } : list).compactMap { URL(string: $0) }
            if self.wifiAt >= self.wifiURLs.count { self.wifiAt = 0 }
            self.wifiErr = [:]
            self.wifiKeysSent = false
            self.wifiFails = 0
            self.wifiNext = Date.distantPast
            self.wifiTimer?.invalidate()
            self.wifiTimer = nil
            if !self.wifiURLs.isEmpty {
                let t = Timer(timeInterval: 5, repeats: true) { [weak self] _ in self?.wifiTick() }
                RunLoop.main.add(t, forMode: .common)
                self.wifiTimer = t
            }
            call.resolve(["wifi": !self.wifiURLs.isEmpty])
        }
    }

    // 機内 Wi‑Fi（Panasonic・Intelsat）の飛行データ。GPS の良い値（ずれ 150m 以内）が20秒来ないときだけ、15秒に1回まで。
    //   前に読めた方から順に試す。どれもつながらなければ間をあける（最長2分）
    private func wifiTick() {
        guard running, !wifiBusy, !wifiURLs.isEmpty, Date() >= wifiNext, Date().timeIntervalSince(lastFix) > 20 else { return }
        wifiBusy = true
        wifiTry(left: wifiURLs.count)
    }

    private func wifiTry(left: Int) {
        guard running, wifiAt < wifiURLs.count else { wifiBusy = false; return }
        let base = wifiURLs[wifiAt]
        let src = (base.host ?? "").hasSuffix("inflightinternet.com") ? "intelsat" : "panasonic"
        var c = URLComponents(url: base, resolvingAgainstBaseURL: false)
        c?.queryItems = [URLQueryItem(name: "t", value: String(Int(Date().timeIntervalSince1970 * 1000)))]
        var req = URLRequest(url: c?.url ?? base, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 4)
        req.setValue("application/json", forHTTPHeaderField: "Accept")
        URLSession.shared.dataTask(with: req) { [weak self] data, res, error in
            let code = (res as? HTTPURLResponse)?.statusCode ?? 0
            let obj: Any? = code == 200 ? data.flatMap { try? JSONSerialization.jsonObject(with: $0) } : nil
            let err = code == 0 ? "net \((error as NSError?)?.code ?? 0)" : (code != 200 ? "http \(code)" : "not json")
            DispatchQueue.main.async { self?.wifiDone(obj, src: src, err: err, left: left) }
        }.resume()
    }

    private func wifiDone(_ obj: Any?, src: String, err: String, left: Int) {
        guard running else { wifiBusy = false; return }
        let w = src == "intelsat" ? intelsatPick(obj) : panasonicPick(obj)
        let ok = w["td_id_fltdata_present_position_latitude"] != nil || w["latitude"] != nil
        if ok {
            wifiBusy = false
            wifiFails = 0
            wifiErr[src] = nil
            wifiNext = Date().addingTimeInterval(15)
            wifiPush(w)
            return
        }
        // 読めなかったわけを web の側に渡す（ログの「機内 Wi‑Fi の読み取り」に出す）。位置の項目が無い応答なら、項目の名前も入っている
        let why = obj == nil ? err : "no position"
        if wifiErr[src] != why {
            wifiErr[src] = why
            var note: [String: Any] = ["src": src, "err": why]
            if let k = w["keys"] { note["keys"] = k }
            wifiPush(note)
        }
        wifiAt = (wifiAt + 1) % wifiURLs.count
        if left > 1 { wifiTry(left: left - 1); return }
        wifiBusy = false
        wifiFails += 1
        wifiNext = Date().addingTimeInterval(min(120, 15 * pow(2, Double(min(wifiFails, 3)))))
    }

    private func wifiPush(_ w: [String: Any]) {
        buf.append(["t": Date().timeIntervalSince1970 * 1000, "w": w])
        if buf.count > FlightLogPlugin.maxPoints { buf.removeFirst(buf.count - FlightLogPlugin.maxPoints) }
        if Date().timeIntervalSince(savedAt) > 15 { save() }
        notifyListeners("pos", data: ["n": buf.count])
    }

    private func panasonicPick(_ obj: Any?) -> [String: Any] {
        var o = obj as? [String: Any]
        if let d = o, d["td_id_fltdata_present_position_latitude"] == nil, let inner = d["data"] as? [String: Any] { o = inner }
        var w: [String: Any] = [:]
        for (k, v) in o ?? [:] where k.hasPrefix("td_id_fltdata_") || k == "td_id_airframe_tail_number" {
            if v is String || v is NSNumber { w[k] = v }   // UserDefaults に入らない null などは外す
        }
        return w
    }

    // Response.flightInfo と Response.systemInfo から、決めた値だけを平らにして取り出す。はじめの1回だけ、入っていた項目の名前（値ではない）も付ける
    private func intelsatPick(_ obj: Any?) -> [String: Any] {
        guard let o = obj as? [String: Any] else { return [:] }
        let r = o["Response"] as? [String: Any] ?? [:]
        var w: [String: Any] = ["src": "intelsat"]
        var keys: [String] = o["Response"] == nil ? o.keys.map { String($0) } : r.keys.map { String($0) }
        for part in ["systemInfo", "flightInfo"] {
            guard let d = r[part] as? [String: Any] else { continue }
            for (k, v) in d {
                keys.append("\(part).\(k)")
                if FlightLogPlugin.intelsatKeys.contains(k), v is String || v is NSNumber { w[k] = v }
            }
        }
        if !wifiKeysSent {
            wifiKeysSent = true
            w["keys"] = Array(keys.sorted().prefix(150))
        }
        return w
    }

    @objc func stop(_ call: CAPPluginCall) {
        DispatchQueue.main.async {
            self.running = false
            self.wifiTimer?.invalidate()
            self.wifiTimer = nil
            self.manager?.stopUpdatingLocation()
            if let m = self.manager { m.allowsBackgroundLocationUpdates = false }
            if #available(iOS 17.0, *) { (self.session as? CLBackgroundActivitySession)?.invalidate() }
            self.session = nil
            self.save()
            call.resolve()
        }
    }

    @objc func take(_ call: CAPPluginCall) {
        DispatchQueue.main.async {
            let out = self.buf
            self.buf = []
            self.save()
            call.resolve(["points": out])
        }
    }

    public func locationManager(_ manager: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
        for l in locations {
            var p: [String: Any] = [
                "t": l.timestamp.timeIntervalSince1970 * 1000,
                "lat": l.coordinate.latitude, "lon": l.coordinate.longitude,
                "acc": l.horizontalAccuracy
            ]
            if l.verticalAccuracy >= 0 { p["alt"] = l.altitude; p["altAcc"] = l.verticalAccuracy }
            if l.speed >= 0 { p["spd"] = l.speed }
            if l.course >= 0 { p["crs"] = l.course }
            if l.horizontalAccuracy >= 0 && l.horizontalAccuracy <= 150 && l.timestamp > lastFix { lastFix = l.timestamp }
            buf.append(p)
        }
        if buf.count > FlightLogPlugin.maxPoints { buf.removeFirst(buf.count - FlightLogPlugin.maxPoints) }
        if Date().timeIntervalSince(savedAt) > 15 { save() }
        notifyListeners("pos", data: ["n": buf.count])
    }

    public func locationManager(_ manager: CLLocationManager, didFailWithError error: Error) {
        if let e = error as? CLError {
            if e.code == .locationUnknown { return }
            notifyListeners("err", data: ["code": e.code == .denied ? "NOT_AUTHORIZED" : "CL\(e.code.rawValue)"])
            return
        }
        notifyListeners("err", data: ["code": "ERR"])
    }

    public func locationManagerDidChangeAuthorization(_ manager: CLLocationManager) {
        let st = manager.authorizationStatus
        if running && (st == .authorizedWhenInUse || st == .authorizedAlways) { manager.startUpdatingLocation() }
    }
}

// 端末の機能（12/22）。アプリの画面（WKWebView）は <a download> と navigator.vibrate を受け取らないので、web の側（src/index.html の devCall）から呼ぶ。
//   shareFile({ name, data }) … 記録の書き出し。data は base64。共有の画面（「"ファイル"に保存」など）を出し、渡せたら completed:true、取り消したら false
//   saveImage({ data })       … 画像を写真に保存（追加だけの許可）。許可がなければ code "DENIED"
//   keepGet() / keepSet({ value }) / keepClear() … ログインの札の控え（12/23）。iOS が WKWebView の保存領域を消しても、ログインし直さずに済むように、この端末のキーチェーンに1つだけ置く
//   tap()                     … 印が確定したときの軽い振動1回（端末の触覚の設定に従う）
@objc(SoraDevicePlugin)
public class SoraDevicePlugin: CAPPlugin, CAPBridgedPlugin {
    public let identifier = "SoraDevicePlugin"
    public let jsName = "SoraDevice"
    public let pluginMethods: [CAPPluginMethod] = [
        CAPPluginMethod(name: "shareFile", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "saveImage", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "tap", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "ready", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "keepGet", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "keepSet", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "keepClear", returnType: CAPPluginReturnPromise)
    ]

    @objc func shareFile(_ call: CAPPluginCall) {
        let name = ((call.getString("name") ?? "") as NSString).lastPathComponent
        guard !name.isEmpty, name != "/", name != "..", let data = Data(base64Encoded: call.getString("data") ?? "") else {
            call.reject("ファイルを作れませんでした", "BAD_DATA")
            return
        }
        let url = FileManager.default.temporaryDirectory.appendingPathComponent(name)
        do {
            try data.write(to: url, options: .atomic)
        } catch {
            call.reject(error.localizedDescription, "WRITE_FAILED")
            return
        }
        DispatchQueue.main.async {
            guard let root = self.bridge?.viewController else {
                call.reject("画面が前に出ていません", "NO_SCENE")
                return
            }
            let sheet = UIActivityViewController(activityItems: [url], applicationActivities: nil)
            sheet.popoverPresentationController?.sourceView = root.view
            sheet.popoverPresentationController?.sourceRect = CGRect(x: root.view.bounds.midX, y: root.view.bounds.midY, width: 0, height: 0)
            var done = false
            sheet.completionWithItemsHandler = { type, completed, _, error in
                // 送り先の中で取り消すと共有の画面に戻る（type あり・completed なし）。まだ選び直せるので待つ
                if done || (!completed && type != nil && error == nil) { return }
                done = true
                try? FileManager.default.removeItem(at: url)
                if let e = error { call.reject(e.localizedDescription, "FAILED") } else { call.resolve(["completed": completed]) }
            }
            root.present(sheet, animated: true)
        }
    }

    @objc func saveImage(_ call: CAPPluginCall) {
        guard let data = Data(base64Encoded: call.getString("data") ?? ""), !data.isEmpty else {
            call.reject("画像を読めませんでした", "BAD_DATA")
            return
        }
        PHPhotoLibrary.requestAuthorization(for: .addOnly) { st in
            guard st == .authorized || st == .limited else {
                call.reject("写真に保存する許可がありません", "DENIED")
                return
            }
            PHPhotoLibrary.shared().performChanges({
                PHAssetCreationRequest.forAsset().addResource(with: .photo, data: data, options: nil)
            }, completionHandler: { ok, error in
                if ok { call.resolve() } else { call.reject(error?.localizedDescription ?? "保存できませんでした", "FAILED") }
            })
        }
    }

    private static let keepInstalled = "soramemo.keep.installed"
    private var keepQuery: [String: Any] {
        [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: "jp.soramemo.app.session", kSecAttrAccount as String: "auth"]
    }

    // キーチェーンはアプリを消しても残る。入れ直したときは前の札を使わず消す（消したらログアウトした、という受け取りに合わせる）
    private func keepFreshInstall() {
        let d = UserDefaults.standard
        if d.bool(forKey: Self.keepInstalled) { return }
        SecItemDelete(keepQuery as CFDictionary)
        d.set(true, forKey: Self.keepInstalled)
    }

    @objc func keepGet(_ call: CAPPluginCall) {
        keepFreshInstall()
        var q = keepQuery
        q[kSecReturnData as String] = true
        q[kSecMatchLimit as String] = kSecMatchLimitOne
        var out: CFTypeRef?
        if SecItemCopyMatching(q as CFDictionary, &out) == errSecSuccess, let data = out as? Data, let v = String(data: data, encoding: .utf8) {
            call.resolve(["value": v])
        } else {
            call.resolve([:])
        }
    }

    @objc func keepSet(_ call: CAPPluginCall) {
        guard let v = call.getString("value"), !v.isEmpty else {
            call.reject("値がありません", "BAD_DATA")
            return
        }
        keepFreshInstall()
        let attrs: [String: Any] = [kSecValueData as String: Data(v.utf8), kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly]
        var st = SecItemUpdate(keepQuery as CFDictionary, attrs as CFDictionary)
        if st == errSecItemNotFound { st = SecItemAdd(keepQuery.merging(attrs) { $1 } as CFDictionary, nil) }
        if st == errSecSuccess { call.resolve() } else { call.reject("控えられませんでした", "KEYCHAIN_\(st)") }
    }

    @objc func keepClear(_ call: CAPPluginCall) {
        SecItemDelete(keepQuery as CFDictionary)
        call.resolve()
    }

    // 最初の画面が描けた（web の skyDone）。起動の絵を外す
    @objc func ready(_ call: CAPPluginCall) {
        DispatchQueue.main.async {
            (self.bridge?.viewController as? AppViewController)?.endSky()
            call.resolve()
        }
    }

    @objc func tap(_ call: CAPPluginCall) {
        DispatchQueue.main.async {
            UIImpactFeedbackGenerator(style: .medium).impactOccurred()
            call.resolve()
        }
    }
}
