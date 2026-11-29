import SwiftUI

enum InstrumentLayout: String, CaseIterable {
    case ribbons = "Ribbons"
    case circular = "Circular instruments"
    case dense = "Dense"
}

/// SHIP in the V3 "quiet" layout (concept 22.11): power bus and IFCS on the left, heading tape,
/// speed tape, G-load, fuel and boost column in the middle with the annunciator stairs and the
/// configuration, weapons / countermeasures / settings / LAST SCAN on the right, pilot strip below.
struct ShipV3View: View {
    @Environment(\.theme) private var t
    @Environment(\.pageWidth) private var pageWidth
    @Environment(\.pageHeight) private var pageHeight
    @AppStorage("instrumentLayout") private var layout = InstrumentLayout.ribbons.rawValue
    private var dense: Bool { layout == InstrumentLayout.dense.rawValue || Q.dense(pageHeight) }
    @Environment(\.horizontalSizeClass) private var sizeClass
    let telemetry: Telemetry?
    let history: [ScanPayload]
    var link: Link? = nil
    var demoScans = false
    var frozenDemo = false
    /// Height of the visible page: the dashboard fills it (tapes and columns stretch, pilot at the bottom).
    var fillHeight: CGFloat? = nil

    var body: some View {
        let v = telemetry?.vehicle
        VStack(alignment: .leading, spacing: dense ? 10 : 18) {
            AlertLine(annunciators: v?.annunciators)
            if sizeClass == .compact {
                VStack(alignment: .leading, spacing: 22) {
                    centre(v)
                    LampStairs(annunciators: v?.annunciators, step: 10)
                    configuration(v)
                    if let link { FlightPowerControls(link: link) }
                    powerBus(v)
                    ifcs(v)
                    weapons(telemetry?.frames?.weapons)
                    lastScan
                }
            } else {
                HStack(alignment: .top, spacing: pageWidth < 1300 ? 18 : 34) {
                    // blocks spread evenly over the height: no hole in the middle
                    VStack(alignment: .leading, spacing: 0) {
                        if let link { FlightPowerControls(link: link) }
                        powerBus(v)
                        Spacer(minLength: dense ? 12 : 26).frame(maxHeight: 44)
                        ifcs(v)
                        Spacer(minLength: 0)
                    }
                    .frame(width: Q.side(pageWidth))
                    VStack(alignment: .leading, spacing: dense ? 10 : 22) {
                        centre(v)
                        LampStairs(annunciators: v?.annunciators) { configuration(v).frame(minWidth: 160, maxWidth: 240).layoutPriority(1) }
                    }
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    VStack(alignment: .leading, spacing: 0) {
                        weapons(telemetry?.frames?.weapons)
                        Spacer(minLength: dense ? 10 : 24).frame(maxHeight: 36)
                        lastScan
                        Spacer(minLength: 0)
                    }
                    .frame(width: Q.side(pageWidth))
                }
                .frame(maxHeight: .infinity, alignment: .top)
            }
            PilotStrip(actor: telemetry?.frames?.actor)
        }
        .frame(minHeight: fillHeight ?? 0, alignment: .top)
        .opacity(telemetry?.isStale("vehicle") == true && v != nil ? 0.75 : 1)
    }

    // MARK: centre

    @ViewBuilder private func centre(_ v: VehicleState?) -> some View {
        if layout == InstrumentLayout.ribbons.rawValue && pageWidth >= 650 {
            tapes(v)
        } else {
            let ins = v?.flight?.instruments
            VStack(alignment: .leading, spacing: 12) {
                HeadingTape(heading: ins?.inSpace == true ? nil : ins?.heading).frame(height: 58)
                if layout == InstrumentLayout.circular.rawValue {
                    let gauges = [
                        RingSpec(id: "fuel", label: L("H-fuel"), fraction: Fmt.fuelFraction(ins?.hydrogenFuel), value: Fmt.fuel(ins?.hydrogenFuel), unit: "", sub: nil, critical: false, word: nil),
                        RingSpec(id: "boost", label: L("BOOST"), fraction: ins?.boost?.reserves, value: Fmt.num(ins?.boost?.reserves.map { $0 * 100 }), unit: "%", sub: nil, critical: ins?.boost?.critical == true, word: ins?.boost?.critical == true ? L("LOW") : nil)
                    ]
                    HStack { ForEach(gauges, id: \.id) { g in QRing(spec: g, size: min(160, (pageWidth - 74) / 2)) } }
                }
                HStack(alignment: .center, spacing: 14) {
                    if layout == InstrumentLayout.ribbons.rawValue {
                        SpeedTape(speed: ins?.speed).frame(width: 128, height: 150)
                    } else { QBig(label: L("Speed"), value: Fmt.num(ins?.speed), unit: "m/s", size: 42) }
                    Spacer(minLength: 0)
                    VerticalSegments(fraction: ins?.boost?.reserves).frame(width: 24, height: 78)
                    QBig(label: L("BOOST"), value: Fmt.num(ins?.boost?.reserves.map { $0 * 100 }), unit: "%", size: 32)
                }
                QRow(label: L("G-LOAD"), value: Fmt.num(ins?.gMeter.flatMap { $0.current ?? ($0.max == nil ? nil : 0) }, 1))
                QRow(label: L("Altitude"), value: ins?.inSpace == true ? L("SPACE") : Fmt.num(ins?.altitude))
                QRow(label: L("Vert speed"), value: ins?.inSpace == true ? "—" : Fmt.num(ins?.verticalSpeedIndicator, 1))
                QRow(label: L("Radar alt"), value: ins?.inSpace == true ? L("SPACE") : Fmt.num(ins?.radarAltitude))
                QRow(label: L("Atmo density"), value: Fmt.num(ins?.atmosphericDensity, 4))
                QRow(label: L("G limit"), value: Fmt.num(ins?.gMeter?.max, 1))
                QRow(label: "G-SAFE", value: QFmt.word(telemetryField(v?.flight?.settings ?? [:], "ifcsGSafe")).0)
                if layout != InstrumentLayout.circular.rawValue {
                    HStack { fuel(L("H-fuel"), ins?.hydrogenFuel); fuel(L("Q-fuel"), ins?.quantumFuel) }
                } else { fuel(L("Q-fuel"), ins?.quantumFuel) }
                QRow(label: L("Engaged"), value: ins?.boost?.engaged.map { $0 ? L("YES") : L("NO") } ?? "—")
                QRow(label: L("Critical"), value: ins?.boost?.critical.map { $0 ? L("YES") : L("NO") } ?? "—")
                QRow(label: L("Output"), value: ins?.boost?.output.map { Fmt.num($0 * 100) + " %" } ?? "—")
            }
        }
    }

    private func tapes(_ v: VehicleState?) -> some View {
        let ins = v?.flight?.instruments
        let space = ins?.inSpace == true
        return VStack(alignment: .leading, spacing: dense ? 8 : 16) {
            // in space the game keeps the last heading frozen: no number there (the PC drops it too)
            HeadingTape(heading: space ? nil : ins?.heading).frame(height: (space || ins?.heading == nil) ? 30 : (dense ? 66 : 70))
            HStack(alignment: .top, spacing: 22) {
                // the tape takes whatever height the page has
                SpeedTape(speed: ins?.speed)
                    .animation(.linear(duration: 0.12), value: ins?.speed)   // telemetry ~10 Hz: glide between frames
                    .frame(width: 150).frame(minHeight: dense ? 220 : 280, maxHeight: .infinity)
                VStack(alignment: .leading, spacing: 0) {
                    VStack(alignment: .leading, spacing: 6) {
                        Text(L("G-LOAD")).font(t.font(Q.s, .semibold)).tracking(2).foregroundStyle(t.dim)
                        HStack(alignment: .firstTextBaseline, spacing: 10) {
                            // proto3: a G-meter that is sent without "current" means 0 g (coasting in space)
                            Text(Fmt.num(ins?.gMeter.map { $0.current ?? ($0.max != nil ? 0 : nil) } ?? nil, 1)).font(t.font(dense ? 40 : Q.xl, .bold)).monospacedDigit().foregroundStyle(t.text)
                            if let mx = ins?.gMeter?.max { Text(L("LIMIT %@", Fmt.num(mx, 1))).font(t.font(Q.m)).foregroundStyle(t.dim) }
                        }
                        QSegBar(fraction: ins?.gMeter.flatMap { g in g.max.flatMap { $0 > 0 ? min(1, (g.current ?? 0) / $0) : nil } },
                                segments: 20, height: 12)
                    }
                    Spacer(minLength: dense ? 8 : 16).frame(maxHeight: 44)
                    HStack(alignment: .top, spacing: 20) {
                        fuel(L("H-fuel"), ins?.hydrogenFuel)
                        fuel(L("Q-fuel"), ins?.quantumFuel)
                    }
                    Spacer(minLength: dense ? 8 : 16).frame(maxHeight: 44)
                    VStack(spacing: 0) {
                        QRow(label: L("Altitude"), value: space ? L("SPACE") : Fmt.num(ins?.altitude), size: Q.m)
                        Spacer(minLength: dense ? 2 : 6).frame(maxHeight: 16)
                        QRow(label: L("Radar alt"), value: space ? L("SPACE") : Fmt.num(ins?.radarAltitude), size: Q.m)
                        Spacer(minLength: dense ? 2 : 6).frame(maxHeight: 16)
                        QRow(label: L("Atmo density"), value: Fmt.num(ins?.atmosphericDensity, 4), size: Q.m)
                        Spacer(minLength: dense ? 2 : 6).frame(maxHeight: 16)
                        QRow(label: L("Vert speed"), value: space ? "—" : Fmt.num(ins?.verticalSpeedIndicator, 1),
                             off: space || ins?.verticalSpeedIndicator == nil, size: Q.m)
                    }
                    Spacer(minLength: 0)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
                boost(ins?.boost).frame(width: 150).frame(maxHeight: .infinity, alignment: .top)
            }
            .frame(maxHeight: .infinity, alignment: .top)
        }
    }

    private func fuel(_ name: String, _ v: Double?) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(name.uppercased()).font(t.font(Q.s, .semibold)).tracking(2).foregroundStyle(t.dim)
            // proto3: an unsent number arrives as 0 (LIVE 4.10 does not send quantum fuel) -> "—"
            let sent = v != nil && v != 0
            Text(sent ? Fmt.fuel(v) : "—").font(t.font(22, .semibold)).monospacedDigit().foregroundStyle(sent ? t.text : t.dim)
            QSegBar(fraction: sent ? Fmt.fuelFraction(v) : nil, segments: 10, height: 9)
        }
    }

    private func boost(_ b: Boost?) -> some View {
        VStack(alignment: .leading, spacing: dense ? 5 : 10) {
            Text(L("BOOST")).font(t.font(Q.s, .semibold)).tracking(2).foregroundStyle(t.dim)
            HStack(alignment: .bottom, spacing: 12) {
                VerticalSegments(fraction: b?.reserves.map { max(0, min(1, $0)) }).frame(width: 34)
                    .frame(minHeight: dense ? 120 : 160, maxHeight: dense ? 190 : 250)
                VStack(alignment: .leading, spacing: 0) {
                    Text(b?.reserves.map { "\(Int(($0 * 100).rounded()))" } ?? "—").font(t.font(Q.xl, .bold)).monospacedDigit()
                        .foregroundStyle(t.text).minimumScaleFactor(0.6)
                    Text("%").font(t.font(Q.m)).foregroundStyle(t.dim)
                }
            }
            Spacer(minLength: 0).frame(maxHeight: 40)
            QRow(label: L("Engaged"), value: b?.engaged.map { $0 ? L("YES") : L("NO") } ?? "—", off: b?.engaged != true, size: 15)
            QRow(label: L("Output"), value: b?.output.map { "\(Int(($0 * 100).rounded())) %" } ?? "—", size: 15)
            QRow(label: L("Critical"), value: b?.critical.map { $0 ? L("YES") : L("NO") } ?? "—", off: b?.critical != true, size: 15)
        }
    }

    private func configuration(_ v: VehicleState?) -> some View {
        let fs = v?.flight?.state
        return QSection(title: L("Configuration")) {
            VStack(spacing: dense ? 1 : 5) {
                QRow(label: L("Gear"), value: word(fs?.gear), off: fs?.gear == nil, size: 15)
                QRow(label: "VTOL", value: word(fs?.vtol), off: fs?.vtol == nil, size: 15)
                QRow(label: L("Landed"), value: fs?.isLanded.map { $0 ? L("YES") : L("NO") } ?? "—", off: fs?.isLanded != true, size: 15)
                QRow(label: L("Transform"), value: word(fs?.transformation), off: fs?.transformation == nil, size: 15)
                QRow(label: L("Doors"), value: word(v?.doors?.openState), off: v?.doors?.openState == nil, size: 15)
                QRow(label: L("Locks"), value: word(v?.doors?.lockState), off: v?.doors?.lockState == nil, size: 15)
                QRow(label: L("Lights"), value: v?.lightsEnabled.map { $0 ? L("ON") : L("OFF") } ?? "—", off: v?.lightsEnabled != true, size: 15)
                if let sectors = v?.shieldSectors, !sectors.isEmpty {
                    Spacer(minLength: 4).frame(maxHeight: 8)
                    ForEach([("fore", "F"), ("starboard", "R"), ("aft", "A"), ("port", "L")], id: \.0) { key, face in
                        let value = sectors[key]
                        QRow(label: L("Shields") + " · " + face, value: value.map { "\(Int(($0 * 100).rounded())) %" } ?? "—",
                             off: (value ?? 0) < 0.55, size: 14)
                    }
                }
            }
        }
    }

    private func word(_ s: String?) -> String { s.map { L(Fmt.words($0)).uppercased() } ?? "—" }

    // MARK: left

    private func powerBus(_ v: VehicleState?) -> some View {
        let p = v?.power ?? [:]
        let on = ShipView.power.filter { telemetryField(p, $0.0) == true }.count
        let known = ShipView.power.filter { telemetryField(p, $0.0) != nil }.count
        return QSection(title: L("Power bus"), trailing: known > 0 ? L("%ld on · %ld off", on, known - on) : nil) {
            // rows share the free height evenly (min 4 pt apart, at most 18): the column has no hole
            VStack(alignment: .leading, spacing: 0) {
                ForEach(Array(ShipView.power.enumerated()), id: \.offset) { i, item in
                    if i > 0 { Spacer(minLength: dense ? 4 : 6).frame(maxHeight: 18) }
                    let val = telemetryField(p, item.0)
                    HStack(spacing: 8) {
                        if i > 0 {
                            // a branch of the bus; switched off = dotted
                            Rectangle().stroke(t.line, style: StrokeStyle(lineWidth: 1, dash: val == true ? [] : [2, 2]))
                                .frame(width: 18, height: 1)
                        }
                        QRow(label: item.1, value: val.map { $0 ? L("ON") : L("OFF") } ?? "—", off: val != true, size: dense ? 14 : 16)
                    }
                    .padding(.leading, i > 0 ? 8 : 0)
                }
            }
        }
    }

    private func ifcs(_ v: VehicleState?) -> some View {
        let s = v?.flight?.settings ?? [:]
        return QSection(title: "IFCS · HUD") {
            let items = ShipView.ifcs
            VStack(alignment: .leading, spacing: 0) {
                ForEach(0 ..< (items.count + 1) / 2, id: \.self) { r in
                    if r > 0 { Spacer(minLength: dense ? 4 : 6).frame(maxHeight: 16) }
                    HStack(spacing: 8) {
                        ForEach([2 * r, 2 * r + 1], id: \.self) { i in
                            if i < items.count {
                                let (w, off) = QFmt.word(telemetryField(s, items[i].0))
                                QRow(label: items[i].1, value: w, off: off, size: dense ? 13 : 14)
                            } else {
                                Color.clear.frame(height: 1)
                            }
                        }
                    }
                }
            }
        }
    }

    // MARK: right

    private func weapons(_ w: WeaponsFrame?) -> some View {
        let list = w?.weapons ?? []
        let ready = list.filter { $0.readyToFire == true }.count
        let cms = w?.countermeasures ?? []
        return VStack(alignment: .leading, spacing: 0) {
            QSection(title: L("Weapons"),
                     trailing: (w?.presetIndex.map { L("group %ld · ", $0) } ?? "") + (list.isEmpty ? "" : L("%ld of %ld ready", ready, list.count))) {
                if list.isEmpty { Text("—").font(t.font(Q.m)).foregroundStyle(t.dim) }
                ForEach(Array(list.enumerated()), id: \.offset) { i, wp in
                    if i > 0 { Spacer(minLength: 2).frame(maxHeight: 12) }
                    HStack(spacing: 8) {
                        Text("\(i + 1)").font(t.font(Q.s)).foregroundStyle(t.dim).frame(width: 14)
                        Text(wp.display ?? wp.name ?? "—").font(t.font(15)).foregroundStyle(t.text).lineLimit(1).truncationMode(.tail)
                        Spacer(minLength: 4)
                        Text(wp.isPowered.map { $0 ? L("ON") : L("OFF") } ?? "—").font(t.font(Q.s, .semibold)).foregroundStyle(wp.isPowered == false ? t.dim : t.text)
                        Text(wp.readyToFire.map { $0 ? L("YES") : L("NO") } ?? "—").font(t.font(Q.s, .semibold)).foregroundStyle(wp.readyToFire == true ? t.text : t.dim)
                        Text(wp.containedInPreset == true ? L("IN") : "—").font(t.font(Q.s, .semibold)).foregroundStyle(t.dim)
                    }
                }
            }
            Spacer(minLength: dense ? 10 : 24).frame(maxHeight: 36)
            QSection(title: L("Countermeasures")) {
                HStack(spacing: 40) {
                    if cms.isEmpty { Text("—").font(t.font(Q.l)).foregroundStyle(t.dim) }
                    ForEach(Array(cms.enumerated()), id: \.offset) { _, c in
                        QBig(label: Fmt.words(c.type), value: c.amount.map(String.init) ?? "—", size: dense ? 30 : 40)
                    }
                }
            }
            Spacer(minLength: dense ? 10 : 24).frame(maxHeight: 36)
            QSection(title: L("Weapon settings")) {
                let s = w?.settings ?? [:]
                let items = ShipView.weaponSettings
                VStack(alignment: .leading, spacing: 0) {
                    ForEach(0 ..< (items.count + 1) / 2, id: \.self) { r in
                        if r > 0 { Spacer(minLength: dense ? 4 : 6).frame(maxHeight: 16) }
                        HStack(spacing: 8) {
                            ForEach([2 * r, 2 * r + 1], id: \.self) { i in
                                if i < items.count {
                                    let v = telemetryField(s, items[i].0)
                                    QRow(label: items[i].1, value: v.map { $0 ? (items[i].0 == "gimbalsLocked" ? L("LOCKED") : L("ON")) : L("OFF") } ?? "—",
                                         off: v != true, size: 14)
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    private var lastScan: some View {
        let s = history.first
        return QSection(title: L("Last scan"), trailing: demoScans ? L("demo values") : nil) {
            if let s {
                HStack(alignment: .firstTextBaseline, spacing: 10) {
                    Image(systemName: "mappin").font(.system(size: 20)).foregroundStyle(t.dim)
                    Text(QFmt.thousands(Double(s.value))).font(t.font(dense ? 34 : 44, .bold)).monospacedDigit().foregroundStyle(t.text)
                        .lineLimit(1).fixedSize()
                    Text(s.status == "unknown" ? L("unknown") : s.headline.uppercased())
                        .font(t.font(Q.m, .semibold)).foregroundStyle(t.text).lineLimit(1).minimumScaleFactor(0.6)
                    Spacer(minLength: 4)
                    TimelineView(.periodic(from: .now, by: 1)) { ctx in
                        let now = frozenDemo ? s.date : ctx.date
                        let ago = max(0, Int(now.timeIntervalSince1970 - s.time))
                        Text(ago < 3600 ? L("%ld s ago", ago) : Fmt.clock(s.date))
                            .font(t.font(Q.s)).foregroundStyle(t.dim).fixedSize()
                    }
                }
                let chips = s.chips ?? []
                HStack(spacing: 30) {
                    ForEach(["ir": L("Target IR"), "em": "EM", "cs": "CS"].sorted { $0.key > $1.key }, id: \.key) { k, name in
                        VStack(alignment: .leading, spacing: 2) {
                            Text(name.uppercased()).font(t.font(Q.s, .semibold)).tracking(1.6).foregroundStyle(t.dim)
                            Text(chips.first { $0.icon == k }?.value.map { QFmt.thousands(Double($0)) } ?? "—")
                                .font(t.font(Q.m, .semibold)).monospacedDigit().foregroundStyle(t.text)
                        }
                    }
                }
            } else {
                Text(L("No scan yet")).font(t.font(Q.m)).foregroundStyle(t.dim)
            }
        }
    }


}

/// Heading tape: tens of degrees with a framed readout in the middle.
struct HeadingTape: View {
    @Environment(\.theme) private var t
    let heading: Double?

    var body: some View {
        GeometryReader { geo in
            let w = geo.size.width
            let h = heading ?? 0
            let pxPerDeg = w / 110
            ZStack(alignment: .top) {
                Canvas { ctx, size in
                    var path = Path()
                    if heading == nil {          // no heading: a plain dim line, no numbers that could be read as one
                        path.move(to: CGPoint(x: 0, y: size.height - 2))
                        path.addLine(to: CGPoint(x: size.width, y: size.height - 2))
                        ctx.stroke(path, with: .color(t.line), style: StrokeStyle(lineWidth: 1, dash: [3, 4]))
                        return
                    }
                    let start = Int((h - 55).rounded(.down))
                    for d in start ... start + 110 where d % 5 == 0 {
                        let x = w / 2 + CGFloat(Double(d) - h) * pxPerDeg
                        let long = d % 10 == 0
                        path.move(to: CGPoint(x: x, y: 26))
                        path.addLine(to: CGPoint(x: x, y: long ? 44 : 36))
                        if long {
                            let dd = ((d % 360) + 360) % 360
                            let label = dd == 0 ? "N" : dd == 90 ? "E" : dd == 180 ? "S" : dd == 270 ? "W" : "\(dd / 10)"
                            ctx.draw(Text(label).font(t.font(Q.s)).foregroundColor(t.dim), at: CGPoint(x: x, y: 12))
                        }
                    }
                    path.move(to: CGPoint(x: 0, y: 44))
                    path.addLine(to: CGPoint(x: size.width, y: 44))
                    ctx.stroke(path, with: .color(t.dim), lineWidth: 1)
                }
                // no heading (space): three dashes, no comment and no frame
                if let heading {
                    Text(Fmt.num(heading.truncatingRemainder(dividingBy: 360), 1) + "°")
                        .font(t.font(Q.l, .bold)).monospacedDigit().foregroundStyle(t.text)
                        .padding(.horizontal, 12).padding(.vertical, 2)
                        .background(t.bg)
                        .overlay(Rectangle().stroke(t.dim, lineWidth: 1))
                } else {
                    Text("— — —").font(t.font(Q.m, .bold)).foregroundStyle(t.dim)
                }
                if heading != nil {
                    Text(L("HEADING")).font(t.font(Q.s, .semibold)).tracking(2).foregroundStyle(t.dim)
                        .frame(maxWidth: .infinity, alignment: .leading).offset(y: 52)
                }
            }
        }
    }
}

/// Vertical speed tape with the current speed in a pointed window.
/// Like an aircraft tape: the window stays in the middle, the scale crawls behind it.
/// Animatable: between telemetry frames the shown value glides instead of jumping.
struct SpeedTape: View, Animatable {
    @Environment(\.theme) private var t
    var speed: Double?
    private var shown: Double

    init(speed: Double?) {
        self.speed = speed
        self.shown = speed ?? 0
    }

    var animatableData: Double {
        get { shown }
        set { shown = newValue }
    }

    /// An even scale around the current value: ±60 m/s visible, label step chosen so labels never touch.
    var body: some View {
        GeometryReader { geo in
            let H = geo.size.height
            let top: CGFloat = 26
            let mid = top + (H - top) / 2
            let v = max(0, shown)
            // adaptive label step: slow = fine scale, fast = coarse (10 / 20 / 50 / 100 per label)
            let range = v < 150 ? 60.0 : v < 400 ? 120.0 : v < 1000 ? 300.0 : 600.0
            let px = (H - top) / CGFloat(2 * range)
            let step = [5.0, 10, 20, 25, 50, 100, 200, 500].first { CGFloat($0) * px >= 34 } ?? 1000
            ZStack(alignment: .topLeading) {
                Text(L("SPEED · M/S")).font(t.font(Q.s, .semibold)).tracking(2).foregroundStyle(t.dim)
                    .lineLimit(1).minimumScaleFactor(0.7).frame(width: geo.size.width, alignment: .leading)
                Canvas { ctx, size in
                    var p = Path()
                    let x = size.width - 20
                    p.move(to: CGPoint(x: x, y: top)); p.addLine(to: CGPoint(x: x, y: H))
                    let minor = step / 2
                    var tick = max(0, ((v - range) / minor).rounded(.down) * minor)
                    while tick <= v + range {
                        let y = mid - CGFloat(tick - v) * px
                        if y >= top && y <= H {
                            let long = abs(tick.truncatingRemainder(dividingBy: step)) < 0.001
                            p.move(to: CGPoint(x: x, y: y)); p.addLine(to: CGPoint(x: x - (long ? 14 : 7), y: y))
                            if long && abs(y - mid) > 40 {   // the window covers the middle
                                ctx.draw(Text("\(Int(tick))").font(t.font(Q.s)).foregroundColor(t.dim), at: CGPoint(x: x - 36, y: y))
                            }
                        }
                        tick += minor
                    }
                    ctx.stroke(p, with: .color(t.line), lineWidth: 1)
                }
                Text(speed == nil ? "—" : "\(Int(shown.rounded()))")
                    .font(t.font(Q.xl, .bold)).monospacedDigit().foregroundStyle(speed == nil ? t.dim : t.text)
                    .minimumScaleFactor(0.6)
                    .frame(width: 112, height: 66)
                    .background(t.bg)
                    .overlay(Rectangle().stroke(t.dim, lineWidth: 1))
                    .offset(y: mid - 33)
            }
        }
    }
}

/// Boost reserve as a column of segments (slanted only on verified cockpit themes).
struct VerticalSegments: View {
    @Environment(\.theme) private var t
    let fraction: Double?
    var count = 16

    var body: some View {
        GeometryReader { geo in
            let gap: CGFloat = 3
            let h = (geo.size.height - gap * CGFloat(count - 1)) / CGFloat(count)
            let on = fraction.map { Int(($0 * Double(count)).rounded()) } ?? 0
            VStack(spacing: gap) {
                ForEach(0 ..< count, id: \.self) { i in
                    let lit = count - 1 - i < on
                    let shape = t.verified ? AnyShape(Slanted(skew: 6)) : AnyShape(Rectangle())
                    if fraction == nil {
                        shape.stroke(t.line, style: StrokeStyle(lineWidth: 1, dash: [2, 2])).frame(height: h)
                    } else {
                        shape.fill(lit ? t.accent : t.line.opacity(0.6)).frame(height: h)
                    }
                }
            }
        }
    }
}


/// Uses the PC's binding catalogue so a custom key map and unavailable actions stay in sync.
struct FlightPowerControls: View {
    @Environment(\.theme) private var t
    let link: Link

    private var channels: [(String, String, String, String)] {
        [("shields", L("Shields"), "shieldGenerators", "v_power_toggle_shields"),
         ("engine", L("Engines"), "engines", "v_power_toggle_thrusters"),
         ("weapons", L("Weapons"), "weapons", "v_power_toggle_weapons")]
    }

    var body: some View {
        let buttons = link.controls?.groups.flatMap(\.buttons) ?? []
        let vehicle = link.telemetry?.vehicle
        QSection(title: L("Power distribution")) {
            VStack(alignment: .leading, spacing: 5) {
                ForEach(channels, id: \.0) { id, label, system, action in
                    HStack {
                        power(action, label: label, state: telemetryField(vehicle?.power ?? [:], system), buttons: buttons)
                        Spacer(minLength: 2)
                        key("v_engineering_assignment_" + id + "_decrease", title: "−", description: label + " −", buttons: buttons)
                        key("v_engineering_assignment_" + id + "_increase", title: "+", description: label + " +", buttons: buttons)
                    }
                }
                HStack {
                    power("v_power_toggle", label: L("Systems"), state: vehicle?.power?["powerplants"], buttons: buttons)
                    key("v_engineering_assignment_reset", title: L("Balance power"), buttons: buttons)
                }
                LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], spacing: 5) {
                    key("v_flightready", title: L("Flight ready"), icon: "power", buttons: buttons)
                    key("v_toggle_landing_system", title: L("Gear") + " · " + (vehicle?.flight?.state?.gear.map { L(Fmt.words($0)) } ?? "—"), icon: "arrow.down.to.line", buttons: buttons)
                    key("v_vtol_toggle", title: "VTOL", icon: "arrow.up.and.down", buttons: buttons)
                    key("v_lights", title: L("Lights"), icon: "lightbulb", buttons: buttons)
                }
                if let result = link.lastResult, !result.ok,
                   result.action.hasPrefix("v_engineering_assignment_") || ["v_power_toggle", "v_flightready"].contains(result.action) {
                    Text(result.reason).font(t.font(13)).foregroundStyle(t.caution)
                }
            }
        }
    }

    private func power(_ action: String, label: String, state: Bool?, buttons: [ControlButton]) -> some View {
        let enabled = link.oneTap.stage == .connected && link.controls?.allowed == true && buttons.contains { $0.action == action && $0.bound }
        return PowerHold(enabled: enabled, action: { link.send(action: action) }) {
            VStack(alignment: .leading) {
                Label(label, systemImage: "power").font(t.font(14, .semibold))
                Text(state.map { $0 ? L("ON") : L("OFF") } ?? "—").font(t.font(13))
            }.padding(.horizontal, 8).frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                .overlay(ThemedFrame(corner: t.corner).stroke(t.line))
        }
    }

    private func key(_ action: String, title: String, description: String? = nil, icon: String? = nil, buttons: [ControlButton]) -> some View {
        let usable = link.oneTap.stage == .connected && link.controls?.allowed == true &&
            buttons.contains { $0.action == action && $0.bound }
        return Button { link.send(action: action) } label: {
            Group { if let icon { Label(title, systemImage: icon) } else { Text(title) } }.font(t.font(14, .semibold)).multilineTextAlignment(.leading)
                .padding(.horizontal, 8).frame(minWidth: 44, minHeight: 44)
                .overlay(Rectangle().stroke(t.line, lineWidth: 1))
        }
        .buttonStyle(.plain).foregroundStyle(usable ? t.accent : t.dim)
        .disabled(!usable).accessibilityLabel(description ?? title)
    }
}
