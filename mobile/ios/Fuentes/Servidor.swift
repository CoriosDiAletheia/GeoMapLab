import Foundation
import UniformTypeIdentifiers
import WebKit

/// Las descargas del motor. Varias a la vez, y «Cancelar» corta las que estén en marcha.
final class Red {
    struct Respuesta { var codigo = 0, cuerpo = Data(), tipo = "", rango = "" }
    static var cancelado = false
    private static let s: URLSession = {
        let c = URLSessionConfiguration.default
        c.httpMaximumConnectionsPerHost = 12
        c.requestCachePolicy = .reloadIgnoringLocalCacheData
        c.httpAdditionalHeaders = ["User-Agent": "GeoMapLab/" + (Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "")]
        return URLSession(configuration: c)
    }()

    static func cancelar(_ si: Bool) { cancelado = si; if si { s.getAllTasks { $0.forEach { $0.cancel() } } } }

    static func pedir(_ metodo: String, _ url: String, _ cab: [String: Any]?, _ cuerpo: Data?, _ segundos: Double, _ fin: @escaping (Respuesta) -> Void) {
        guard url.hasPrefix("https://"), let u = URL(string: url) else { return fin(Respuesta()) }
        var q = URLRequest(url: u, timeoutInterval: max(5, segundos))
        q.httpMethod = metodo; q.httpBody = cuerpo
        cab?.forEach { q.setValue("\($1)", forHTTPHeaderField: $0) }
        s.dataTask(with: q) { d, r, _ in
            guard let h = r as? HTTPURLResponse, let d = d else { return fin(Respuesta()) }
            fin(Respuesta(codigo: h.statusCode, cuerpo: d, tipo: h.value(forHTTPHeaderField: "Content-Type") ?? "", rango: h.value(forHTTPHeaderField: "Content-Range") ?? ""))
        }.resume()
    }

    /// {u: direcciones, p: [[dirección, desde, hasta]], s: segundos} → por pieza: código (4), largo (4), total del archivo (8) y los bytes.
    static func lote(_ d: [String: Any], _ fin: @escaping (Data) -> Void) {
        let u = d["u"] as? [String] ?? [], p = d["p"] as? [[Int]] ?? [], t = d["s"] as? Double ?? 40
        var r = [Respuesta](repeating: Respuesta(), count: p.count)
        let g = DispatchGroup(), c = NSLock()
        for (i, q) in p.enumerated() where !cancelado {
            g.enter()
            pedir("GET", u[q[0]], q[1] >= 0 ? ["Range": "bytes=\(q[1])-\(q[2])", "Accept-Encoding": "identity"] : nil, nil, t) { x in c.lock(); r[i] = x; c.unlock(); g.leave() }
        }
        g.notify(queue: .global()) {
            var o = Data(capacity: r.reduce(0) { $0 + $1.cuerpo.count + 16 })
            for x in r {
                let total = x.rango.split(separator: "/").last.flatMap { Int64($0) } ?? Int64(x.cuerpo.count)
                withUnsafeBytes(of: Int32(x.codigo).bigEndian) { o.append(contentsOf: $0) }
                withUnsafeBytes(of: Int32(x.cuerpo.count).bigEndian) { o.append(contentsOf: $0) }
                withUnsafeBytes(of: total.bigEndian) { o.append(contentsOf: $0) }
                o.append(x.cuerpo)
            }
            fin(o)
        }
    }
}

/// Contesta, sin salir del teléfono, lo que la página y el motor piden a geomaplab://app/. No abre ningún puerto.
final class Servidor: NSObject, WKURLSchemeHandler {
    static let base = "geomaplab://app/"
    private let a: Almacen, www = Bundle.main.resourceURL!.appendingPathComponent("www")
    private let cola = DispatchQueue(label: "servidor", qos: .userInitiated, attributes: .concurrent)
    private var vivas = Set<ObjectIdentifier>()                         // WebKit truena si se contesta una petición que ya canceló

    init(_ a: Almacen) { self.a = a }

    func webView(_ w: WKWebView, stop t: WKURLSchemeTask) { vivas.remove(ObjectIdentifier(t)) }

    func webView(_ w: WKWebView, start t: WKURLSchemeTask) {
        vivas.insert(ObjectIdentifier(t))
        let q = t.request
        cola.async { self.atender(q) { cod, d, tipo, cab in DispatchQueue.main.async { self.da(t, q, cod, d, tipo, cab) } } }
    }

    private func da(_ t: WKURLSchemeTask, _ q: URLRequest, _ cod: Int, _ d: Data, _ tipo: String, _ cab: [String: String]) {
        guard vivas.remove(ObjectIdentifier(t)) != nil else { return }
        let h = ["Content-Type": tipo, "Content-Length": "\(d.count)", "Cache-Control": "no-store"].merging(cab) { $1 }
        t.didReceive(HTTPURLResponse(url: q.url!, statusCode: cod, httpVersion: "HTTP/1.1", headerFields: h)!)
        t.didReceive(d)
        t.didFinish()
    }

    typealias Fin = (Int, Data, String, [String: String]) -> Void

    private func atender(_ q: URLRequest, _ fin: @escaping Fin) {
        let u = q.url!, c = URLComponents(url: u, resolvingAgainstBaseURL: false)!, p = u.path
        do {
            if p.hasPrefix("/_n/") {
                guard q.value(forHTTPHeaderField: "X-GeoMapLab") == "1" else { return fin(403, Data(), "text/plain", [:]) }
                // URLSearchParams escribe los espacios como «+»
                let v = Dictionary((c.percentEncodedQuery ?? "").split(separator: "&").map { s -> (String, String) in let x = s.split(separator: "=", maxSplits: 1, omittingEmptySubsequences: false).map { $0.replacingOccurrences(of: "+", with: " ").removingPercentEncoding ?? "" }; return (x[0], x.count > 1 ? x[1] : "") }, uniquingKeysWith: { $1 })
                return try nativo(String(p.dropFirst(4)), v, fin)
            }
            if p == "/proxy" { return proxy(c.percentEncodedQuery ?? "", fin) }
            let f = p.hasPrefix("/resultados/") ? try a.ruta("resultados", String(p.dropFirst(12))) : www.appendingPathComponent(p == "/" ? "index.html" : p).standardizedFileURL
            guard p.hasPrefix("/resultados/") || f.path.hasPrefix(www.standardizedFileURL.path) else { return fin(403, Data(), "text/plain", [:]) }
            fin(200, try Data(contentsOf: f, options: .mappedIfSafe), Servidor.tipo(f.pathExtension), [:])
        } catch { fin(404, Data(), "text/plain", [:]) }
    }

    private func json(_ v: Any, _ fin: Fin) { fin(200, (try? JSONSerialization.data(withJSONObject: v, options: .fragmentsAllowed)) ?? Data("null".utf8), "application/json", [:]) }

    private func nativo(_ que: String, _ v: [String: String], _ fin: @escaping Fin) throws {
        let s = { (k: String) in v[k] ?? "" }
        let objeto = { try JSONSerialization.jsonObject(with: Data(s("q").utf8)) as? [String: Any] ?? [:] }
        switch que {
        case "info":
            let d = (try? FileManager.default.attributesOfFileSystem(forPath: a.resultados.path)[.systemSize] as? Int) ?? 0
            json(["plataforma": "ios", "memoria_mb": ProcessInfo.processInfo.physicalMemory / 1048576, "disco": d, "idioma": Servidor.idioma], fin)
        case "espera": Thread.sleep(forTimeInterval: min(1, (Double(s("ms")) ?? 0) / 1000)); json(NSNull(), fin)
        case "libre": json((try? a.resultados.resourceValues(forKeys: [.volumeAvailableCapacityForImportantUsageKey]).volumeAvailableCapacityForImportantUsage) ?? 0, fin)
        case "cancelado": json(Red.cancelado, fin)
        case "clave": if s("que") == "borrar" { a.borrarClave(s("k")); json("", fin) } else { json(a.leerClave(s("k")), fin) }
        case "sincronizar": json(["error": a.sincronizar(s("papel"), Int(s("n")) ?? 0)], fin)
        case "lista": fin(200, try a.lista(s("raiz")), "application/json", [:])
        case "leer": fin(200, try Data(contentsOf: a.ruta(s("raiz"), s("ruta")), options: .mappedIfSafe), "application/octet-stream", [:])
        case "orden": try a.orden(s("raiz"), s("que"), s("ruta"), s("a")); json(NSNull(), fin)
        case "red":
            let d = try objeto()
            Red.pedir(d["m"] as? String ?? "GET", d["u"] as? String ?? "", d["c"] as? [String: Any], (d["b"] as? String).flatMap { Data(base64Encoded: $0) }, d["s"] as? Double ?? 60) { r in fin(200, r.cuerpo, "application/octet-stream", ["X-Estado": "\(r.codigo)", "X-Tipo": r.tipo, "X-Rango": r.rango]) }
        case "lote": Red.lote(try objeto()) { fin(200, $0, "application/octet-stream", [:]) }
        case "paquete":
            let h = try FileHandle(forReadingFrom: www.appendingPathComponent("infra.bin")), x = UInt64(s("a")) ?? 0, y = UInt64(s("b")) ?? 0
            defer { try? h.close() }
            try h.seek(toOffset: x)
            fin(200, try h.read(upToCount: Int(y - x + 1)) ?? Data(), "application/octet-stream", [:])
        default: fin(404, Data(), "text/plain", [:])
        }
    }

    /// Servicios que no dejan que una página los consulte directo. La misma lista que en escritorio.
    private func proxy(_ q0: String, _ fin: @escaping Fin) {
        var q = q0, rango: String?
        if q.hasPrefix("r="), let k = q.firstIndex(of: "&") { rango = String(q[q.index(q.startIndex, offsetBy: 2)..<k]).removingPercentEncoding; q = String(q[q.index(after: k)...]) }
        let url = String(q.dropFirst(2)).removingPercentEncoding ?? ""
        guard ["copernicus-dem-30m.s3.amazonaws.com", "esa-worldcover.s3.eu-central-1.amazonaws.com", "webservices.volcano.si.edu", "gaia.inegi.org.mx"].contains(URL(string: url)?.host ?? "") else { return fin(403, Data(), "text/plain", [:]) }
        Red.pedir("GET", url, rango.map { ["Range": $0] }, nil, 60) { r in
            guard r.codigo == 200 || r.codigo == 206 else { return fin(r.codigo == 404 ? 404 : 502, Data(), "text/plain", [:]) }
            fin(200, r.cuerpo, r.tipo, r.rango.isEmpty ? ["Cache-Control": "max-age=86400"] : ["X-Content-Range": r.rango])
        }
    }

    static var idioma: String { UserDefaults.standard.string(forKey: "idioma") ?? (Almacen.ingles ? "en" : "es") }

    static func tipo(_ ext: String) -> String {
        switch ext.lowercased() {
        case "js", "mjs": return "text/javascript"
        case "wasm": return "application/wasm"
        case "html": return "text/html; charset=utf-8"
        case "css": return "text/css; charset=utf-8"
        case "json": return "application/json"
        case "ttf": return "font/ttf"
        default: return UTType(filenameExtension: ext)?.preferredMIMEType ?? "application/octet-stream"
        }
    }
}
