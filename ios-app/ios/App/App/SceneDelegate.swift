import UIKit
import Capacitor
import AuthenticationServices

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
        bridge?.registerPluginInstance(StorePlugin())   // 12/10 そらメモ＋の App Store の課金の準備（web の IAP_ON が false のあいだは呼ばれない）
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
