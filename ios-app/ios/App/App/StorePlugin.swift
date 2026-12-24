import Foundation
import StoreKit
import Capacitor

// そらメモ＋の App Store のサブスクリプション（StoreKit 2）。
//   web の側（src/index.html の IAP_ON）が false だと、どのメソッドも呼ばれない（App Store に何も問い合わせない・画面に何も出ない）。
//   web の側から Store.xxx() で呼ぶ：
//     products({ ids })        → { products: [{ id, name, price, period, trial }] }（値段は App Store の表示のまま。例「¥500」。trial は無料体験の長さ。ない・もう使った人は空）
//     purchase({ id, account }) → { jws }（買えた購入の記録。サーバーの plus-apple に送る）。取り消し CANCELED・承認待ち PENDING
//     current()                → { jws: [...] }（いま有効なサブスクリプションの記録）
//     restore()                → { jws: [...] }（AppStore.sync のあとの current）
//     manage()                 → App Store の「サブスクリプションの管理」を開く
//     start()                  → アプリの外での更新・返金などを見張り、"transaction" で { jws } を送る
@objc(StorePlugin)
public class StorePlugin: CAPPlugin, CAPBridgedPlugin {
    public let identifier = "StorePlugin"
    public let jsName = "Store"
    public let pluginMethods: [CAPPluginMethod] = [
        CAPPluginMethod(name: "products", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "purchase", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "current", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "restore", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "manage", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "start", returnType: CAPPluginReturnPromise)
    ]
    private var updates: Task<Void, Never>?

    deinit { updates?.cancel() }

    private func periodText(_ p: Product.SubscriptionPeriod?) -> String {
        guard let p = p else { return "" }
        switch p.unit {
        case .day: return "\(p.value)day"
        case .week: return "\(p.value)week"
        case .month: return "\(p.value)month"
        case .year: return "\(p.value)year"
        @unknown default: return ""
        }
    }

    @objc func products(_ call: CAPPluginCall) {
        let ids = (call.getArray("ids") as? [String]) ?? []
        Task {
            do {
                let list = try await Product.products(for: ids)
                var out: [[String: String]] = []
                for p in list {
                    var trial = ""
                    if let sub = p.subscription, let offer = sub.introductoryOffer, offer.paymentMode == .freeTrial, await sub.isEligibleForIntroOffer {
                        trial = self.periodText(offer.period)
                    }
                    out.append(["id": p.id, "name": p.displayName, "price": p.displayPrice, "period": self.periodText(p.subscription?.subscriptionPeriod), "trial": trial])
                }
                call.resolve(["products": out])
            } catch {
                call.reject(error.localizedDescription, "FAILED")
            }
        }
    }

    @objc func purchase(_ call: CAPPluginCall) {
        guard let id = call.getString("id") else { call.reject("商品がありません", "BAD"); return }
        let account = call.getString("account").flatMap { UUID(uuidString: $0) }
        Task {
            do {
                guard let product = try await Product.products(for: [id]).first else { call.reject("商品が見つかりません", "NO_PRODUCT"); return }
                var opts: Set<Product.PurchaseOption> = []
                if let a = account { opts.insert(.appAccountToken(a)) }   // サーバーで「誰の購入か」を確かめる（ログイン中の人の ID）
                let result = try await product.purchase(options: opts)
                switch result {
                case .success(let v):
                    guard case .verified(let tx) = v else { call.reject("購入の記録を確かめられませんでした", "UNVERIFIED"); return }
                    await tx.finish()
                    call.resolve(["jws": v.jwsRepresentation])
                case .userCancelled:
                    call.reject("取り消しました", "CANCELED")
                case .pending:
                    call.reject("承認を待っています", "PENDING")   // ファミリー共有の「承認と購入のリクエスト」など
                @unknown default:
                    call.reject("買えませんでした", "FAILED")
                }
            } catch {
                call.reject(error.localizedDescription, "FAILED")
            }
        }
    }

    private func currentJws() async -> [String] {
        var out: [String] = []
        for await v in Transaction.currentEntitlements {
            if case .verified(let tx) = v, tx.productType == .autoRenewable { out.append(v.jwsRepresentation) }
        }
        return out
    }

    @objc func current(_ call: CAPPluginCall) {
        Task { call.resolve(["jws": await self.currentJws()]) }
    }

    @objc func restore(_ call: CAPPluginCall) {
        Task {
            do { try await AppStore.sync() } catch {
                if let e = error as? StoreKitError, case .userCancelled = e { call.reject("取り消しました", "CANCELED"); return }
                call.reject(error.localizedDescription, "FAILED"); return
            }
            call.resolve(["jws": await self.currentJws()])
        }
    }

    @objc func manage(_ call: CAPPluginCall) {
        Task { @MainActor in
            guard let scene = self.bridge?.webView?.window?.windowScene else { call.reject("画面がありません", "FAILED"); return }
            do { try await AppStore.showManageSubscriptions(in: scene); call.resolve() } catch { call.reject(error.localizedDescription, "FAILED") }
        }
    }

    @objc func start(_ call: CAPPluginCall) {
        if updates == nil {
            updates = Task.detached { [weak self] in
                for await v in Transaction.updates {
                    guard case .verified(let tx) = v else { continue }
                    await tx.finish()
                    self?.notifyListeners("transaction", data: ["jws": v.jwsRepresentation], retainUntilConsumed: true)
                }
            }
        }
        call.resolve()
    }
}
