import SceneKit
import SwiftUI

/// Fankit holoviewer model of the current ship: plain neutral material, slow
/// turn, drag to rotate. No recolouring, textures or effects on the model.
enum HologramLoader {
    private static var cache: [String: SCNNode] = [:]
    private static let lock = NSLock()

    /// Builds (or returns the cached) node. Heavy: call off the main thread.
    static func node(for model: Fankit.Model) -> SCNNode? {
        lock.lock()
        if let n = cache[model.slug] { lock.unlock(); return n.clone() }
        lock.unlock()
        guard let url = Fankit.shared.url(of: model),
              let packed = try? Data(contentsOf: url),
              let raw = try? (packed as NSData).decompressed(using: .zlib) as Data,
              raw.count > 12, raw.prefix(4) == Data("SCSM".utf8) else { return nil }
        let v = Int(raw.withUnsafeBytes { $0.loadUnaligned(fromByteOffset: 4, as: UInt32.self) })
        let t = Int(raw.withUnsafeBytes { $0.loadUnaligned(fromByteOffset: 8, as: UInt32.self) })
        guard raw.count == 12 + v * 12 + t * 12 else { return nil }
        let posData = raw.subdata(in: 12 ..< 12 + v * 12)
        let idxData = raw.subdata(in: 12 + v * 12 ..< raw.count)

        // smooth vertex normals (the CTM normals are not stored by the converter)
        var normals = [SIMD3<Float>](repeating: .zero, count: v)
        posData.withUnsafeBytes { pb in
            idxData.withUnsafeBytes { ib in
                let p = pb.bindMemory(to: Float.self)
                let ix = ib.bindMemory(to: UInt32.self)
                for k in 0 ..< t {
                    let a = Int(ix[k * 3]), b = Int(ix[k * 3 + 1]), c = Int(ix[k * 3 + 2])
                    let pa = SIMD3(p[a * 3], p[a * 3 + 1], p[a * 3 + 2])
                    let pbv = SIMD3(p[b * 3], p[b * 3 + 1], p[b * 3 + 2])
                    let pc = SIMD3(p[c * 3], p[c * 3 + 1], p[c * 3 + 2])
                    let n = simd_cross(pbv - pa, pc - pa)
                    normals[a] += n; normals[b] += n; normals[c] += n
                }
            }
        }
        for i in 0 ..< v {
            let len = simd_length(normals[i])
            normals[i] = len > 0 ? normals[i] / len : SIMD3(0, 1, 0)
        }
        let normalData = normals.withUnsafeBufferPointer { buf in
            Data(bytes: buf.baseAddress!, count: v * MemoryLayout<SIMD3<Float>>.stride)
        }
        let src = SCNGeometrySource(data: posData, semantic: .vertex, vectorCount: v, usesFloatComponents: true,
                                    componentsPerVector: 3, bytesPerComponent: 4, dataOffset: 0, dataStride: 12)
        let nsrc = SCNGeometrySource(data: normalData, semantic: .normal, vectorCount: v, usesFloatComponents: true,
                                     componentsPerVector: 3, bytesPerComponent: 4, dataOffset: 0,
                                     dataStride: MemoryLayout<SIMD3<Float>>.stride)
        let element = SCNGeometryElement(data: idxData, primitiveType: .triangles, primitiveCount: t, bytesPerIndex: 4)
        let geo = SCNGeometry(sources: [src, nsrc], elements: [element])
        let m = SCNMaterial()
        m.lightingModel = .lambert
        m.diffuse.contents = UIColor(white: 0.80, alpha: 1)   // neutral, not themed
        m.isDoubleSided = true
        geo.materials = [m]

        let node = SCNNode(geometry: geo)
        let (mn, mx) = node.boundingBox
        let size = max(mx.x - mn.x, mx.y - mn.y, mx.z - mn.z)
        let s = size > 0 ? 2 / size : 1
        node.scale = SCNVector3(s, s, s)
        node.position = SCNVector3(-(mn.x + mx.x) / 2 * s, -(mn.y + mx.y) / 2 * s, -(mn.z + mx.z) / 2 * s)
        let holder = SCNNode()
        holder.addChildNode(node)
        lock.lock(); cache[model.slug] = holder; lock.unlock()
        return holder.clone()
    }

    static func scene(with node: SCNNode, spin: Bool) -> (SCNScene, SCNNode) {
        let scene = SCNScene()
        scene.background.contents = UIColor.clear
        let pivot = SCNNode()
        pivot.addChildNode(node)
        pivot.eulerAngles = SCNVector3(0.0, 0.6, 0)
        scene.rootNode.addChildNode(pivot)
        if spin { pivot.runAction(.repeatForever(.rotateBy(x: 0, y: .pi * 2, z: 0, duration: 48))) }
        let cam = SCNNode()
        cam.camera = SCNCamera()
        cam.camera?.fieldOfView = 32
        cam.position = SCNVector3(0, 0.95, 2.7)
        cam.look(at: SCNVector3(0, 0, 0))
        scene.rootNode.addChildNode(cam)
        let key = SCNNode()
        key.light = SCNLight()
        key.light?.type = .directional
        key.light?.intensity = 900
        key.eulerAngles = SCNVector3(-0.8, 0.5, 0)
        scene.rootNode.addChildNode(key)
        let fill = SCNNode()
        fill.light = SCNLight()
        fill.light?.type = .ambient
        fill.light?.intensity = 350
        scene.rootNode.addChildNode(fill)
        return (scene, cam)
    }

    /// Offscreen picture (for screenshots; SceneKit views do not render in ImageRenderer).
    static func snapshot(of model: Fankit.Model, size: CGSize) -> UIImage? {
        guard let node = node(for: model), let device = MTLCreateSystemDefaultDevice() else { return nil }
        let (scene, cam) = scene(with: node, spin: false)
        let r = SCNRenderer(device: device, options: nil)
        r.scene = scene
        r.pointOfView = cam
        return r.snapshot(atTime: 0, with: CGSize(width: size.width * 2, height: size.height * 2), antialiasingMode: .multisampling4X)
    }
}

/// The Ship screen's hologram panel content.
struct HologramView: View {
    @Environment(\.theme) private var t
    let pick: Fankit.Pick
    var still: UIImage? = nil   // used by screenshots

    @State private var scene: SCNScene?
    @State private var camera: SCNNode?
    @State private var loadedSlug: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            ZStack {
                if let still {
                    Image(uiImage: still).resizable().scaledToFit()
                } else if let scene {
                    SceneView(scene: scene, pointOfView: camera, options: [.allowsCameraControl])
                } else if model != nil {
                    ProgressView().tint(t.dim)
                } else {
                    Text(L("No hologram for this ship")).font(t.font(14)).foregroundStyle(t.dim)
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            Text(caption).font(t.font(12)).foregroundStyle(t.dim).lineLimit(1)
        }
        .task(id: model?.slug) { await load() }
    }

    private var model: Fankit.Model? {
        switch pick {
        case .exact(let m), .manufacturer(let m): return m
        case .none: return nil
        }
    }

    private var caption: String {
        switch pick {
        case .exact(let m): return m.name + L(" · drag to turn")
        case .manufacturer(let m): return L("Not this ship — %@, same manufacturer", m.name)
        case .none: return Fankit.shared.models.isEmpty ? L("Fankit models not installed") : ""
        }
    }

    private func load() async {
        guard still == nil, let m = model, loadedSlug != m.slug else { return }
        let node = await Task.detached(priority: .utility) { HologramLoader.node(for: m) }.value
        guard let node else { return }
        let (s, c) = HologramLoader.scene(with: node, spin: true)
        scene = s
        camera = c
        loadedSlug = m.slug
    }
}
