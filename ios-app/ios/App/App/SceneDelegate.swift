import UIKit
import Capacitor
import AuthenticationServices
import CoreLocation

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
            call.resolve()
        }
    }

    @objc func stop(_ call: CAPPluginCall) {
        DispatchQueue.main.async {
            self.running = false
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
