import CoreLocation
import QuickLook
import UIKit
import UserNotifications
import WebKit

@main
final class App: UIResponder, UIApplicationDelegate {
    var window: UIWindow?
    func application(_ a: UIApplication, didFinishLaunchingWithOptions o: [UIApplication.LaunchOptionsKey: Any]?) -> Bool {
        window = UIWindow(frame: UIScreen.main.bounds)
        window?.rootViewController = Principal()
        window?.makeKeyAndVisible()
        return true
    }
}

/// La única pantalla: un WKWebView con la app adentro, y lo que hace falta pedirle al teléfono.
final class Principal: UIViewController, WKScriptMessageHandler, WKNavigationDelegate, WKUIDelegate, CLLocationManagerDelegate, QLPreviewControllerDataSource {
    private let almacen = Almacen(), lugar = CLLocationManager()
    private lazy var servidor = Servidor(almacen)
    private var web: WKWebView!, hoja: WKWebView?, alCargarHoja: (() -> Void)?
    private var esperanLugar: [Int] = [], mejor: CLLocation?, siguiendo = false, oscuros = false, previo: URL?
    private var tarea = UIBackgroundTaskIdentifier.invalid

    override var preferredStatusBarStyle: UIStatusBarStyle { oscuros ? .darkContent : .lightContent }

    private func nueva(_ marco: CGRect) -> WKWebView {
        let c = WKWebViewConfiguration()
        c.setURLSchemeHandler(servidor, forURLScheme: "geomaplab")
        c.allowsInlineMediaPlayback = true
        return WKWebView(frame: marco, configuration: c)
    }

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = UIColor(red: 15 / 255, green: 18 / 255, blue: 16 / 255, alpha: 1)
        web = nueva(view.bounds)
        web.configuration.userContentController.add(self, name: "gml")
        web.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        web.isOpaque = false
        web.backgroundColor = view.backgroundColor
        web.scrollView.contentInsetAdjustmentBehavior = .never
        web.scrollView.bounces = false
        web.scrollView.isScrollEnabled = false
        web.navigationDelegate = self
        web.uiDelegate = self
        #if DEBUG
        if #available(iOS 16.4, *) { web.isInspectable = true }
        #endif
        view.addSubview(web)
        lugar.delegate = self
        lugar.desiredAccuracy = kCLLocationAccuracyBest
        web.load(URLRequest(url: URL(string: Servidor.base + "index.html")!))
    }

    #if DEBUG
    /// tests/ios.sh abre la app con GML_PRUEBA (código de tests/ios.js) y lee lo que deja en datos/prueba.json.
    private func probar() {
        guard let js = ProcessInfo.processInfo.environment["GML_PRUEBA"] else { return }
        web.callAsyncJavaScript(js, arguments: [:], in: nil, in: .page) { r in
            if case .failure(let e) = r { self.nota("fallo", "\(e)") }
        }
    }
    private func nota(_ nombre: String, _ t: String) { try? Data(t.utf8).write(to: almacen.datos.appendingPathComponent("prueba-\(nombre).json")) }
    #endif

    // MARK: lo que llama la página
    func userContentController(_ u: WKUserContentController, didReceive m: WKScriptMessage) {
        guard let d = m.body as? [String: Any], let metodo = d["metodo"] as? String else { return }
        let a = d["args"] as? [Any] ?? [], id = d["id"] as? Int ?? 0, s = { (i: Int) in i < a.count ? a[i] as? String ?? "" : "" }, si = { (i: Int) in i < a.count && (a[i] as? Bool ?? false) }
        switch metodo {
        case "escribir": almacen.escribir(s(0), a[1] as? Int ?? 0, s(2), s(3), si(4), si(5), s(6)); return
        case "clave": almacen.guardarClave(s(0), a[1] as? Int ?? 0, s(2), s(3)); return
        case "cancelar": Red.cancelar(si(0))
        case "despierto": UIApplication.shared.isIdleTimerDisabled = si(0)
        case "servicio": trabajando(si(0))
        case "aviso": avisar(s(0), s(1))
        case "web": if let u = URL(string: s(0)) { UIApplication.shared.open(u) }
        case "idioma": UserDefaults.standard.set(s(0), forKey: "idioma")
        case "barra": oscuros = si(0); setNeedsStatusBarAppearanceUpdate()
        case "imprimir":
            let p = UIPrintInteractionController.shared, i = UIPrintInfo.printInfo()
            i.jobName = s(0); p.printInfo = i; p.printFormatter = web.viewPrintFormatter(); p.present(animated: true)
        case "pdf": pdf(id, s(0), s(1)); return
        case "ubicacion": esperanLugar.append(id); ubicar(); return
        case "seguir": siguiendo = si(0); if siguiendo { lugar.startUpdatingLocation() } else { lugar.stopUpdatingLocation() }
        case "abrir":
            previo = try? almacen.ruta("resultados", s(0))
            let q = QLPreviewController(); q.dataSource = self; present(q, animated: true)
        case "compartir", "descargas": compartir(id, metodo == "compartir" ? a.first as? [String] ?? [] : [s(0)]); return
        #if DEBUG
        case "nota": nota("pasos", s(0))
        #endif
        default: contesta(id, false, metodo); return
        }
        contesta(id, true, nil)
    }

    private func contesta(_ id: Int, _ bien: Bool, _ valor: Any?) {
        let v = (try? JSONSerialization.data(withJSONObject: valor ?? NSNull(), options: .fragmentsAllowed)).flatMap { String(data: $0, encoding: .utf8) } ?? "null"
        DispatchQueue.main.async { self.web.evaluateJavaScript("Nativo._r(\(id),\(bien),\(v))") }
    }

    /// iOS da un rato extra al salir de la app; si el cálculo es largo hay que dejarla abierta.
    private func trabajando(_ si: Bool) {
        UIApplication.shared.isIdleTimerDisabled = si
        if si { UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound]) { _, _ in } }
        if tarea != .invalid { UIApplication.shared.endBackgroundTask(tarea); tarea = .invalid }
        if si { tarea = UIApplication.shared.beginBackgroundTask { [weak self] in guard let t = self?.tarea else { return }; UIApplication.shared.endBackgroundTask(t); self?.tarea = .invalid } }
    }

    private func avisar(_ titulo: String, _ texto: String) {
        let c = UNMutableNotificationContent(); c.title = titulo; c.body = texto
        UNUserNotificationCenter.current().add(UNNotificationRequest(identifier: "listo", content: c, trigger: nil))
    }

    private func compartir(_ id: Int, _ rutas: [String]) {
        DispatchQueue.global().async {
            do {
                let us = try rutas.map { try self.almacen.paraCompartir($0) }
                DispatchQueue.main.async {
                    let v = UIActivityViewController(activityItems: us, applicationActivities: nil)
                    v.popoverPresentationController?.sourceView = self.view
                    v.popoverPresentationController?.sourceRect = CGRect(x: self.view.bounds.midX, y: self.view.bounds.maxY - 60, width: 1, height: 1)
                    self.present(v, animated: true)
                    self.contesta(id, true, nil)
                }
            } catch { self.contesta(id, false, error.localizedDescription) }
        }
    }

    func numberOfPreviewItems(in c: QLPreviewController) -> Int { previo == nil ? 0 : 1 }
    func previewController(_ c: QLPreviewController, previewItemAt i: Int) -> QLPreviewItem { previo! as NSURL }

    // MARK: PDF del reporte, en hojas carta
    private final class Hojas: UIPrintPageRenderer {
        override var paperRect: CGRect { CGRect(x: 0, y: 0, width: 612, height: 792) }
        override var printableRect: CGRect { paperRect.insetBy(dx: 40, dy: 45) }
    }

    private func pdf(_ id: Int, _ html: String, _ sale: String) {
        let w = nueva(CGRect(x: 0, y: 0, width: 612, height: 792))
        w.isHidden = true
        w.navigationDelegate = self
        view.insertSubview(w, at: 0)
        hoja = w
        alCargarHoja = { [weak self] in
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.6) {
                guard let self = self else { return }
                let r = Hojas(), d = NSMutableData()
                r.addPrintFormatter(w.viewPrintFormatter(), startingAtPageAt: 0)
                UIGraphicsBeginPDFContextToData(d, r.paperRect, nil)
                for i in 0..<max(1, r.numberOfPages) { UIGraphicsBeginPDFPage(); r.drawPage(at: i, in: UIGraphicsGetPDFContextBounds()) }
                UIGraphicsEndPDFContext()
                let bien = (try? d.write(to: self.almacen.ruta("resultados", sale), options: .atomic)) != nil
                w.removeFromSuperview(); self.hoja = nil
                self.contesta(id, true, bien)
            }
        }
        w.load(URLRequest(url: URL(string: Servidor.base + "resultados/" + (html.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) ?? ""))!))
    }

    func webView(_ w: WKWebView, didFinish n: WKNavigation!) {
        if w === hoja { alCargarHoja?(); alCargarHoja = nil }
        #if DEBUG
        if w === web { probar() }
        #endif
    }

    // MARK: navegación
    func webView(_ w: WKWebView, decidePolicyFor n: WKNavigationAction, decisionHandler d: @escaping (WKNavigationActionPolicy) -> Void) {
        if let u = n.request.url, !["geomaplab", "about", "blob"].contains(u.scheme ?? "") { UIApplication.shared.open(u); return d(.cancel) }
        d(.allow)
    }

    func webView(_ w: WKWebView, createWebViewWith c: WKWebViewConfiguration, for n: WKNavigationAction, windowFeatures f: WKWindowFeatures) -> WKWebView? {
        if let u = n.request.url { UIApplication.shared.open(u) }
        return nil
    }

    /// Casi siempre falta de memoria: se vuelve a abrir y se dice.
    func webViewWebContentProcessDidTerminate(_ w: WKWebView) {
        guard w === web else { return }
        trabajando(false)
        w.reload()
        let m = Almacen.ingles ? "The phone ran out of memory and GeoMapLab restarted. Try a larger pixel or fewer maps at a time." : "Al teléfono se le acabó la memoria y GeoMapLab se reinició. Prueba con un píxel mayor o menos mapas a la vez."
        let v = UIAlertController(title: "GeoMapLab", message: m, preferredStyle: .alert)
        v.addAction(UIAlertAction(title: "OK", style: .default))
        present(v, animated: true)
    }

    // MARK: ubicación
    private func ubicar() {
        switch lugar.authorizationStatus {
        case .notDetermined: lugar.requestWhenInUseAuthorization()
        case .denied, .restricted: sinLugar(Almacen.ingles ? "GeoMapLab does not have permission to use your location. Turn it on in Settings." : "GeoMapLab no tiene permiso para usar tu ubicación. Actívalo en Ajustes.")
        default:
            mejor = nil
            lugar.startUpdatingLocation()
            DispatchQueue.main.asyncAfter(deadline: .now() + 6) { self.entregar() }
            DispatchQueue.main.asyncAfter(deadline: .now() + 25) { if !self.esperanLugar.isEmpty { self.sinLugar(Almacen.ingles ? "No location signal. Go outdoors and try again." : "Sin señal de ubicación. Sal a un lugar abierto y vuelve a intentarlo.") } }
        }
    }

    func locationManagerDidChangeAuthorization(_ m: CLLocationManager) { if !esperanLugar.isEmpty, m.authorizationStatus != .notDetermined { ubicar() } }

    func locationManager(_ m: CLLocationManager, didUpdateLocations ls: [CLLocation]) {
        guard let l = ls.last, l.horizontalAccuracy >= 0 else { return }
        if mejor == nil || l.horizontalAccuracy <= mejor!.horizontalAccuracy || l.timestamp.timeIntervalSince(mejor!.timestamp) > 8 { mejor = l }
        if siguiendo, let d = try? JSONSerialization.data(withJSONObject: valor(mejor!)) { web.evaluateJavaScript("Movil.posicion(\(String(data: d, encoding: .utf8)!))") }
        if mejor!.horizontalAccuracy <= 20 { entregar() }
    }

    func locationManager(_ m: CLLocationManager, didFailWithError e: Error) { }

    private func valor(_ l: CLLocation) -> [String: Any] { ["lat": l.coordinate.latitude, "lon": l.coordinate.longitude, "precision": l.horizontalAccuracy, "alt": l.verticalAccuracy > 0 ? l.altitude as Any : NSNull()] }

    private func entregar() {
        guard let l = mejor, !esperanLugar.isEmpty else { return }
        esperanLugar.forEach { contesta($0, true, valor(l)) }
        esperanLugar = []
        if !siguiendo { lugar.stopUpdatingLocation() }
    }

    private func sinLugar(_ m: String) { esperanLugar.forEach { contesta($0, false, m) }; esperanLugar = []; if !siguiendo { lugar.stopUpdatingLocation() } }
}
