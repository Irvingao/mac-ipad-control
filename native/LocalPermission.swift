import AVFoundation
import AppKit
import CoreBluetooth

// A first-run permission check has no capture session, HID worker or device access.
final class LocalPermission: NSObject, NSApplicationDelegate, CBCentralManagerDelegate {
  private var manager: CBCentralManager?
  private var cameraPending = false
  private let file = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(
    "Library/Application Support/Local iPad Control/permission-state")
  private func state(_ text: String, final: Bool = false) {
    try? (text + "\n").write(to: file, atomically: true, encoding: .utf8)
    if final { NSApplication.shared.terminate(nil) }
  }
  func applicationDidFinishLaunching(_ notification: Notification) {
    state("bluetooth")
    switch CBManager.authorization {
    case .allowedAlways: camera()
    case .notDetermined:
      manager = CBCentralManager(
        delegate: self, queue: .main, options: [CBCentralManagerOptionShowPowerAlertKey: false])
    default: state("bluetooth-denied", final: true)
    }
  }
  func centralManagerDidUpdateState(_ manager: CBCentralManager) {
    if CBManager.authorization == .allowedAlways {
      camera()
    } else if CBManager.authorization != .notDetermined {
      state("bluetooth-denied", final: true)
    }
  }
  private func camera() {
    guard !cameraPending else { return }
    cameraPending = true
    state("camera")
    if AVCaptureDevice.authorizationStatus(for: .video) == .authorized {
      state("authorized", final: true)
      return
    }
    AVCaptureDevice.requestAccess(for: .video) { allowed in
      DispatchQueue.main.async { self.state(allowed ? "authorized" : "camera-denied", final: true) }
    }
  }
}
