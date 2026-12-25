import AppKit
import SwiftUI

@main
struct PierApp {
    static func main() {
        let app = NSApplication.shared
        let delegate = AppDelegate()
        app.delegate = delegate
        app.setActivationPolicy(.regular)
        app.run()
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate {
    private var engine: Engine!
    private var chat: Chat!
    private var screen: Screen!
    private var updater: Updater!
    private var window: NSWindow!

    func applicationDidFinishLaunching(_ notification: Notification) {
        MainActor.assumeIsolated {
            engine = Engine()
            chat = Chat(port: engine.port)
            screen = Screen()
            updater = Updater()
            updater.start(macs: { [engine] in 1 + (engine?.status?.partners.count ?? 0) })
        }
        NSApp.mainMenu = Self.menu()

        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1180, height: 760),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable, .fullSizeContentView],
                          backing: .buffered, defer: false)
        WindowChrome.configure(window)
        window.title = "Pier"
        window.minSize = NSSize(width: 860, height: 560)
        window.isReleasedWhenClosed = false
        window.delegate = self
        window.setFrameAutosaveName("PierMain")

        let root = MainView(engine: engine, chat: chat, screen: screen, updater: updater)
            .background(WindowGlass())
            .buttonBorderShape(.capsule)
        let frame = NSRect(origin: .zero, size: window.frame.size)
        let hosting = WindowHostingView(rootView: AnyView(root))
        hosting.frame = frame
        let container = NSView(frame: frame)
        container.addSubview(hosting)
        window.contentView = container
        if !window.setFrameUsingName("PierMain") { window.center() }
        window.makeKeyAndOrderFront(nil)
        WindowChrome.placeTrafficLights(on: window)
        NSApp.activate()
        DispatchQueue.main.async { self.window.invalidateShadow() }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func applicationWillTerminate(_ notification: Notification) {
        MainActor.assumeIsolated { engine.shutdown() }
    }

    @objc func newChat(_ sender: Any?) {
        MainActor.assumeIsolated {
            chat.new()
            screen.pane = .chat
        }
    }

    @objc func checkForUpdates(_ sender: Any?) {
        Task { @MainActor in
            let answered = await updater.check(manual: true)
            guard updater.available == nil else { return }  // the button is in the window now
            let alert = NSAlert()
            alert.messageText = answered ? "You have the newest Pier" : "Couldn't look for a newer Pier"
            alert.informativeText = answered ? "Version \(updater.current)" : "Check your internet connection and try again."
            alert.runModal()
        }
    }

    @objc func toggleDailyCheck(_ sender: NSMenuItem) {
        MainActor.assumeIsolated { updater.checksDaily.toggle() }
    }

    @objc func validateMenuItem(_ item: NSMenuItem) -> Bool {
        MainActor.assumeIsolated {
            if item.action == #selector(toggleDailyCheck(_:)) { item.state = updater.checksDaily ? .on : .off }
            return item.action != #selector(checkForUpdates(_:)) || !updater.isBusy
        }
    }

    func windowDidResize(_ notification: Notification) {
        (notification.object as? NSWindow)?.invalidateShadow()
    }

    private static func menu() -> NSMenu {
        let main = NSMenu()
        let appItem = NSMenuItem()
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "About Pier", action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "Check for Updates…", action: #selector(AppDelegate.checkForUpdates(_:)), keyEquivalent: "")
        appMenu.addItem(withTitle: "Check Every Day", action: #selector(AppDelegate.toggleDailyCheck(_:)), keyEquivalent: "")
            .toolTip = "Asks pier.paperknife.app, which counts how many Macs use Pier: its version, macOS, chip, the day it was installed and the number of paired Macs. No ID, no models, no chats."
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "Hide Pier", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        appMenu.addItem(withTitle: "Quit Pier", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu
        main.addItem(appItem)

        let fileItem = NSMenuItem()
        let file = NSMenu(title: "File")
        file.addItem(withTitle: "New Chat", action: #selector(AppDelegate.newChat(_:)), keyEquivalent: "n")
        fileItem.submenu = file
        main.addItem(fileItem)

        let editItem = NSMenuItem()
        let edit = NSMenu(title: "Edit")
        edit.addItem(withTitle: "Undo", action: Selector(("undo:")), keyEquivalent: "z")
        edit.addItem(withTitle: "Redo", action: Selector(("redo:")), keyEquivalent: "Z")
        edit.addItem(.separator())
        edit.addItem(withTitle: "Cut", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        edit.addItem(withTitle: "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        edit.addItem(withTitle: "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        edit.addItem(withTitle: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editItem.submenu = edit
        main.addItem(editItem)

        let windowItem = NSMenuItem()
        let windowMenu = NSMenu(title: "Window")
        windowMenu.addItem(withTitle: "Minimize", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        windowMenu.addItem(withTitle: "Close", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        windowItem.submenu = windowMenu
        main.addItem(windowItem)
        NSApp.windowsMenu = windowMenu
        return main
    }
}

/// Lets the window frame define the hosting view's size instead of the content hugging it.
final class WindowHostingView: NSHostingView<AnyView> {
    required init(rootView: AnyView) {
        super.init(rootView: rootView)
        sizingOptions = []
        safeAreaRegions = []
        translatesAutoresizingMaskIntoConstraints = true
        autoresizingMask = [.width, .height]
    }

    @MainActor required dynamic init?(coder: NSCoder) {
        fatalError("init(coder:) is not supported")
    }
}
