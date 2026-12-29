import Foundation
import Security

/// Los archivos del motor (datos y resultados) y la clave de OpenTopography, en el llavero del teléfono.
final class Almacen {
    let datos: URL, resultados: URL
    private let cond = NSCondition()
    private var hechos: [String: Int] = [:], abiertos: [String: FileHandle] = [:], error = ""
    private let cola = DispatchQueue(label: "almacen")
    static let ingles = Locale.preferredLanguages.first?.hasPrefix("es") != true

    init() {
        let fm = FileManager.default
        datos = fm.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("datos").standardizedFileURL
        resultados = fm.urls(for: .documentDirectory, in: .userDomainMask)[0].standardizedFileURL      // visible en la app Archivos
        try? fm.createDirectory(at: datos, withIntermediateDirectories: true)
        try? fm.createDirectory(at: resultados, withIntermediateDirectories: true)
    }

    /// Ninguna ruta puede salir de su carpeta.
    func ruta(_ raiz: String, _ r: String) throws -> URL {
        let b = raiz == "datos" ? datos : resultados
        let f = r.isEmpty ? b : b.appendingPathComponent(r).standardizedFileURL
        guard f.path == b.path || f.path.hasPrefix(b.path + "/") else { throw CocoaError(.fileReadNoPermission) }
        return f
    }

    // MARK: escritura por partes, en orden
    func escribir(_ papel: String, _ n: Int, _ raiz: String, _ r: String, _ inicio: Bool, _ fin: Bool, _ b64: String) {
        cola.async {
            let k = raiz + "/" + r, fm = FileManager.default
            do {
                let f = try self.ruta(raiz, r), t = URL(fileURLWithPath: f.path + ".parte")
                if inicio {
                    try fm.createDirectory(at: f.deletingLastPathComponent(), withIntermediateDirectories: true)
                    try? self.abiertos.removeValue(forKey: k)?.close()
                    guard fm.createFile(atPath: t.path, contents: nil) else { throw CocoaError(.fileWriteUnknown) }
                    self.abiertos[k] = try FileHandle(forWritingTo: t)
                }
                guard let h = self.abiertos[k], let d = Data(base64Encoded: b64) else { throw CocoaError(.fileWriteUnknown) }
                try h.write(contentsOf: d)
                if fin {
                    try h.close()
                    self.abiertos[k] = nil
                    if rename(t.path, f.path) != 0 { throw CocoaError(.fileWriteUnknown) }
                }
            } catch {
                let nombre = (r as NSString).lastPathComponent
                self.error = Almacen.ingles ? "Could not save “\(nombre)”. Check the free space on the phone." : "No se pudo guardar «\(nombre)». Revisa el espacio libre del teléfono."
            }
            self.listo(papel, n)
        }
    }

    private func listo(_ papel: String, _ n: Int) { cond.lock(); hechos[papel] = n; cond.broadcast(); cond.unlock() }

    /// Espera a que lo escrito hasta el número n esté en disco. Devuelve el error, si hubo.
    func sincronizar(_ papel: String, _ n: Int) -> String {
        cond.lock(); defer { cond.unlock() }
        let hasta = Date().addingTimeInterval(60)
        while (hechos[papel] ?? 0) < n { if !cond.wait(until: hasta) { return Almacen.ingles ? "The phone took too long to save." : "El teléfono tardó demasiado en guardar." } }
        let e = error; error = ""
        return e
    }

    // MARK: carpetas
    func lista(_ raiz: String) throws -> Data {
        let b = try ruta(raiz, ""), claves: [URLResourceKey] = [.isDirectoryKey, .fileSizeKey, .contentModificationDateKey]
        var r: [[Any]] = []
        if let e = FileManager.default.enumerator(at: b, includingPropertiesForKeys: claves) {
            for case let u as URL in e {
                let v = try u.resourceValues(forKeys: Set(claves)), p = u.standardizedFileURL.path
                if p.hasSuffix(".parte") || !p.hasPrefix(b.path + "/") { continue }
                r.append([String(p.dropFirst(b.path.count + 1)).precomposedStringWithCanonicalMapping, v.isDirectory == true ? -1 : (v.fileSize ?? 0), Int((v.contentModificationDate?.timeIntervalSince1970 ?? 0) * 1000)])
            }
        }
        return try JSONSerialization.data(withJSONObject: r)
    }

    func orden(_ raiz: String, _ que: String, _ r: String, _ a: String) throws {
        let fm = FileManager.default, f = try ruta(raiz, r)
        if que == "carpeta" { try fm.createDirectory(at: f, withIntermediateDirectories: true); return }
        if f.path == (try ruta(raiz, "")).path { return }                // la carpeta raíz nunca se toca
        if que == "borrar", fm.fileExists(atPath: f.path) { try fm.removeItem(at: f) }
        if que == "mover" {
            let g = try ruta(raiz, a)
            try fm.createDirectory(at: g.deletingLastPathComponent(), withIntermediateDirectories: true)
            if rename(f.path, g.path) != 0 { throw CocoaError(.fileWriteUnknown) }
        }
    }

    /// Un archivo para compartir: el mismo, o la carpeta hecha ZIP (lo hace el sistema).
    func paraCompartir(_ r: String) throws -> URL {
        let f = try ruta("resultados", r)
        var dir: ObjCBool = false
        guard FileManager.default.fileExists(atPath: f.path, isDirectory: &dir), dir.boolValue else { return f }
        let z = FileManager.default.temporaryDirectory.appendingPathComponent((r.isEmpty ? "GeoMapLab" : r.replacingOccurrences(of: "/", with: " ")) + ".zip")
        var fallo: NSError?, copia: Error?
        NSFileCoordinator().coordinate(readingItemAt: f, options: .forUploading, error: &fallo) { u in
            do { try? FileManager.default.removeItem(at: z); try FileManager.default.copyItem(at: u, to: z) } catch { copia = error }
        }
        if let e = fallo ?? copia as NSError? { throw e }
        return z
    }

    // MARK: claves
    private func consulta(_ k: String) -> [String: Any] { [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: "GeoMapLab", kSecAttrAccount as String: k] }

    func guardarClave(_ papel: String, _ n: Int, _ k: String, _ v: String) {
        cola.async {
            SecItemDelete(self.consulta(k) as CFDictionary)
            let q = self.consulta(k).merging([kSecValueData as String: Data(v.utf8), kSecAttrAccessible as String: kSecAttrAccessibleWhenUnlockedThisDeviceOnly]) { $1 }
            if SecItemAdd(q as CFDictionary, nil) != errSecSuccess { self.error = Almacen.ingles ? "The phone did not allow storing the key." : "El teléfono no dejó guardar la clave." }
            self.listo(papel, n)
        }
    }

    func leerClave(_ k: String) -> String {
        var r: CFTypeRef?
        let q = consulta(k).merging([kSecReturnData as String: true, kSecMatchLimit as String: kSecMatchLimitOne]) { $1 }
        return SecItemCopyMatching(q as CFDictionary, &r) == errSecSuccess ? String(data: r as? Data ?? Data(), encoding: .utf8) ?? "" : ""
    }

    func borrarClave(_ k: String) { SecItemDelete(consulta(k) as CFDictionary) }
}
