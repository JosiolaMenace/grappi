// Fenêtre Mac autour du serveur local app.py.
import AppKit
import WebKit

// La langue choisie dans les réglages de Grappi ; l'anglais par défaut.
let french: Bool = {
    let file = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent("Library/Application Support/Grappi/reglages.json")
    guard let data = try? Data(contentsOf: file),
          let settings = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else { return false }
    return settings["language"] as? String == "fr"
}()

func tr(_ fr: String, _ en: String) -> String { french ? fr : en }

final class AppDelegate: NSObject, NSApplicationDelegate, WKUIDelegate {
    var window: NSWindow!
    var web: WKWebView!
    let server = Process()
    let keepAlive = Pipe()   // fermé quand Grappi quitte : le serveur s'arrête alors
    var activity: NSObjectProtocol?

    func applicationDidFinishLaunching(_ notification: Notification) {
        buildMenu()
        // Sans cela, macOS ralentit les téléchargements quand la fenêtre est cachée (App Nap).
        activity = ProcessInfo.processInfo.beginActivity(
            options: .userInitiatedAllowingIdleSystemSleep, reason: tr("Recherches et téléchargements", "Searches and downloads"))
        web = WKWebView(frame: .zero)
        web.uiDelegate = self
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 760, height: 820),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.title = "Grappi"
        window.contentView = web
        window.center()
        window.setFrameAutosaveName("Grappi")
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        startServer()
    }

    func startServer() {
        let resources = Bundle.main.resourcePath!
        let paths = ["/opt/homebrew/bin/python3.13", "/opt/homebrew/bin/python3", "/usr/local/bin/python3"]
        guard let python = paths.first(where: { FileManager.default.isExecutableFile(atPath: $0) }) else {
            return fail(tr("Python est introuvable. Installe-le avec : brew install python", "Python was not found. Install it with: brew install python"))
        }
        var env = ProcessInfo.processInfo.environment
        env["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
        env["PYTHONPATH"] = resources + "/python"
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["GRAPPI_APP"] = "1"
        env["YTDL_PORT"] = "0"
        let output = Pipe()
        server.executableURL = URL(fileURLWithPath: python)
        server.arguments = ["-u", resources + "/app.py"]
        server.environment = env
        server.standardInput = keepAlive
        server.standardOutput = output
        server.qualityOfService = .userInitiated
        do { try server.run() } catch { return fail(error.localizedDescription) }
        DispatchQueue.global().async {
            let line = String(decoding: output.fileHandleForReading.availableData, as: UTF8.self)
            DispatchQueue.main.async {
                guard let url = URL(string: line.trimmingCharacters(in: .whitespacesAndNewlines)),
                      url.host == "127.0.0.1" else { return self.fail(tr("Le moteur n'a pas démarré.", "The engine did not start.")) }
                self.web.load(URLRequest(url: url))
            }
        }
    }

    // Sans cela, WKWebView ignore les messages d'erreur de la page.
    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping () -> Void) {
        let alert = NSAlert()
        alert.messageText = message
        alert.runModal()
        completionHandler()
    }

    func fail(_ message: String) {
        let alert = NSAlert()
        alert.messageText = tr("Grappi ne peut pas démarrer", "Grappi cannot start")
        alert.informativeText = message
        alert.runModal()
        NSApp.terminate(nil)
    }

    // Sans menu Édition, ⌘V ne fonctionne pas dans la fenêtre.
    func buildMenu() {
        let main = NSMenu()
        func add(_ title: String, _ items: [(String, Selector, String)]) {
            let menu = NSMenu(title: title)
            for (label, action, key) in items { menu.addItem(withTitle: label, action: action, keyEquivalent: key) }
            let item = NSMenuItem()
            item.submenu = menu
            main.addItem(item)
        }
        add("Grappi", [(tr("Masquer Grappi", "Hide Grappi"), #selector(NSApplication.hide(_:)), "h"),
                       (tr("Quitter Grappi", "Quit Grappi"), #selector(NSApplication.terminate(_:)), "q")])
        add(tr("Édition", "Edit"), [(tr("Annuler", "Undo"), Selector(("undo:")), "z"),
                        (tr("Couper", "Cut"), #selector(NSText.cut(_:)), "x"),
                        (tr("Copier", "Copy"), #selector(NSText.copy(_:)), "c"),
                        (tr("Coller", "Paste"), #selector(NSText.paste(_:)), "v"),
                        (tr("Tout sélectionner", "Select All"), #selector(NSText.selectAll(_:)), "a")])
        add(tr("Fenêtre", "Window"), [(tr("Réduire", "Minimize"), #selector(NSWindow.performMiniaturize(_:)), "m"),
                        (tr("Fermer", "Close"), #selector(NSWindow.performClose(_:)), "w")])
        NSApp.mainMenu = main
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
