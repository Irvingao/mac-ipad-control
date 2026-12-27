// Local Codex extension. Serialized by the same actions mutex as the upstream keyboard.
// Only the registered primary tablet, no host switching, raw bytes, held buttons or typing.
extension HIDInputWorker {
  fileprivate func pointerAction(_ fields: Object) throws -> Object {
    func number(_ key: String, _ range: ClosedRange<Int>) throws -> Int {
      guard let value = fields[key] as? NSNumber,
        CFGetTypeID(value) != CFBooleanGetTypeID(),
        let n = Int(exactly: value.doubleValue), range.contains(n)
      else {
        throw ServiceError("invalid_argument", "指针参数无效。")
      }
      return n
    }
    let peer = try HostBinding.read(AppPaths.run.appendingPathComponent("peer.json"))
    guard peer.family == "ipad", let usb = peer.usbID, let primary = initialPeer, peer == primary,
      let device = fields["device"] as? String,
      try DeviceProfile.identity(address: peer.address, usbHash: usb) == device,
      let mode = fields["mode"] as? String,
      fields["epoch"] as? String == pointerEpoch,
      !FileManager.default.fileExists(
        atPath: AppPaths.run.appendingPathComponent("control-paused").path)
    else {
      throw ServiceError("pointer_guard", "服务、目标或暂停状态变化，已拒绝操作。")
    }
    let expected = try number("expected", 0...Int.max)
    let (session, serial, available) = DispatchQueue.main.sync {
      (
        transport.readyInputChannel(), transport.inputStatus["inputReports"] as? Int,
        transport.inputStatus["reportDescriptorBytes"] as? Int
      )
    }
    guard let channel = session, serial == expected, available == ClassicHIDDescriptor.active.count
    else {
      throw ServiceError("pointer_changed", "蓝牙输入会话发生变化。")
    }
    var sent = 0
    func emit(_ report: [UInt8]) throws {
      try DispatchQueue.main.sync { try transport.sendInput(report, on: channel) }
      sent += 1
    }
    switch mode {
    case "relative":
      let dx = try number("dx", -100...100)
      let dy = try number("dy", -100...100)
      guard dx != 0 || dy != 0 else { throw ServiceError("invalid_argument", "空移动。") }
      let count = try number("repeat", 1...12)
      for index in 0..<count {
        if index > 0 { Thread.sleep(forTimeInterval: 0.036) }
        try emit([0xa1, 2, 0, UInt8(truncatingIfNeeded: dx), UInt8(truncatingIfNeeded: dy)])
      }
    case "wheel":
      let count = try number("repeat", 1...12)
      let wheel = try number("wheel", -5...5)
      guard wheel != 0 else { throw ServiceError("invalid_argument", "空滚动。") }
      for index in 0..<count {
        if index > 0 { Thread.sleep(forTimeInterval: 0.064) }
        try emit([0xa1, 4, UInt8(truncatingIfNeeded: wheel), 0])
      }
    case "hover", "left":
      let w = try number("width", 300...4096)
      let h = try number("height", 300...4096)
      let x = try number("x", 0...(w - 1))
      let y = try number("y", 0...(h - 1))
      let args: Object = [
        "x": x, "y": y, "screenWidth": w, "screenHeight": h,
        "button": "left", "count": 1, "targetHost": "ipad",
      ]
      let timing = try InputTiming.current(
        at: AppPaths.run.appendingPathComponent("input-timing.json"))
      try performHIDAction(
        mode == "left" ? .click : .move, args, caps: false, timing: timing, send: emit)
    default: throw ServiceError("invalid_argument", "不支持的指针操作。")
    }
    return [
      "device": device, "reports": sent, "serial": expected + sent, "mode": mode,
      "epoch": pointerEpoch,
    ]
  }
}
