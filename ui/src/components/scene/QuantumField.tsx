import { useFrame } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import * as THREE from "three";
import { PAL } from "./palette";
import { QUANTUM_ORIGIN, range, SECTION, smooth, story } from "./story";

const BARS = 8;
const MARKED = 5;
const WAVE_PTS = 80;

/** Bloch sphere, orbiting qubits, amplitude-amplification bars and an entangled pair. */
export function QuantumField() {
  const root = useRef<THREE.Group>(null);
  const arrow = useRef<THREE.Group>(null);
  const rings = useRef<THREE.Group>(null);
  const bars = useRef<(THREE.Mesh | null)[]>([]);
  const barGroup = useRef<THREE.Group>(null);
  const pairA = useRef<THREE.Mesh>(null);
  const pairB = useRef<THREE.Mesh>(null);
  const field = useRef<THREE.Points>(null);

  const wave = useMemo(() => {
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(WAVE_PTS * 3), 3));
    const m = new THREE.LineBasicMaterial({ color: PAL.quantum, transparent: true, opacity: 0.9, toneMapped: false });
    return new THREE.Line(g, m);
  }, []);

  const fieldGeo = useMemo(() => {
    const n = 900;
    const arr = new Float32Array(n * 3);
    let s = 11;
    const r = () => ((s = (s * 16807) % 2147483647) / 2147483647);
    for (let i = 0; i < n; i++) {
      const rad = 3.5 + r() * 6;
      const th = r() * Math.PI * 2;
      const ph = Math.acos(2 * r() - 1);
      arr[i * 3] = rad * Math.sin(ph) * Math.cos(th);
      arr[i * 3 + 1] = rad * Math.cos(ph) * 0.6;
      arr[i * 3 + 2] = rad * Math.sin(ph) * Math.sin(th) - 2;
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(arr, 3));
    return g;
  }, []);

  const qubitMat = useMemo(
    () => new THREE.MeshBasicMaterial({ color: PAL.quantum, toneMapped: false }),
    [],
  );
  const lineMat = useMemo(
    () => new THREE.MeshBasicMaterial({ color: PAL.iris, transparent: true, opacity: 0.35, toneMapped: false }),
    [],
  );

  useFrame((state) => {
    const s = story.screens;
    const t = state.clock.elapsedTime;
    if (!root.current) return;
    const appear = smooth(range(s, SECTION.chipVth + 0.3, SECTION.quantum));
    root.current.visible = appear > 0.001;
    if (!root.current.visible) return;
    const wide = story.aspect > 1.1;
    root.current.scale.setScalar((0.5 + appear * 0.5) * (wide ? 1 : 0.7));
    if (barGroup.current) barGroup.current.position.x = wide ? -1.1 : 0.1;

    if (arrow.current) {
      // precession around a tilted axis + slow nutation
      const theta = 0.9 + Math.sin(t * 0.7) * 0.35;
      const phi = t * 1.1;
      arrow.current.rotation.set(0, phi, theta);
    }
    if (rings.current) {
      rings.current.children.forEach((c, i) => {
        c.rotation.z = t * (0.35 + i * 0.18) * (i % 2 ? -1 : 1);
      });
    }
    // Grover-style amplitude amplification: marked state grows as sin^2((2k+1)θ)
    const k = (t * 0.45) % 4;
    const th = Math.asin(1 / Math.sqrt(BARS));
    const pMarked = Math.pow(Math.sin((2 * k + 1) * th), 2);
    const pOther = (1 - pMarked) / (BARS - 1);
    bars.current.forEach((b, i) => {
      if (!b) return;
      const p = i === MARKED ? pMarked : pOther;
      const h = 0.08 + p * 1.3;
      b.scale.y = h;
      b.position.y = -2.3 + h / 2;
    });

    const a = t * 0.8;
    const ax = wide ? 3.7 : 2.2, ay = 0.4;
    if (pairA.current && pairB.current) {
      pairA.current.position.set(ax + Math.cos(a) * 0.9, ay + Math.sin(a * 1.3) * 0.5, Math.sin(a) * 0.9);
      pairB.current.position.set(ax - Math.cos(a) * 0.9, ay - Math.sin(a * 1.3) * 0.5, -Math.sin(a) * 0.9);
      const pos = wave.geometry.getAttribute("position") as THREE.BufferAttribute;
      const A = pairA.current.position;
      const B = pairB.current.position;
      for (let i = 0; i < WAVE_PTS; i++) {
        const u = i / (WAVE_PTS - 1);
        const amp = Math.sin(u * Math.PI) * 0.18;
        pos.setXYZ(
          i,
          THREE.MathUtils.lerp(A.x, B.x, u),
          THREE.MathUtils.lerp(A.y, B.y, u) + Math.sin(u * 18 - t * 6) * amp,
          THREE.MathUtils.lerp(A.z, B.z, u) + Math.cos(u * 18 - t * 6) * amp,
        );
      }
      pos.needsUpdate = true;
    }
    if (field.current) field.current.rotation.y = t * 0.03;
  });

  return (
    <group ref={root} position={QUANTUM_ORIGIN.toArray()}>
      <points ref={field} geometry={fieldGeo}>
        <pointsMaterial color={PAL.iris} size={0.035} transparent opacity={0.7} sizeAttenuation toneMapped={false} />
      </points>

      {/* Bloch sphere */}
      <group>
        <mesh>
          <sphereGeometry args={[1.6, 48, 32]} />
          <meshPhysicalMaterial color="#9fd8ef" transparent opacity={0.12} roughness={0.05} metalness={0} clearcoat={1} depthWrite={false} side={THREE.DoubleSide} />
        </mesh>
        <mesh>
          <sphereGeometry args={[1.605, 24, 16]} />
          <meshBasicMaterial color={PAL.iris} wireframe transparent opacity={0.12} toneMapped={false} />
        </mesh>
        <mesh rotation={[Math.PI / 2, 0, 0]}>
          <torusGeometry args={[1.6, 0.008, 6, 96]} />
          <meshBasicMaterial color={PAL.iris} toneMapped={false} />
        </mesh>
        {[0, 1, 2].map((i) => (
          <mesh key={i} rotation={i === 0 ? [0, 0, 0] : i === 1 ? [0, 0, Math.PI / 2] : [Math.PI / 2, 0, 0]} material={lineMat}>
            <cylinderGeometry args={[0.006, 0.006, 3.8, 6]} />
          </mesh>
        ))}
        {/* |0> and |1> poles */}
        <mesh position={[0, 1.6, 0]} material={qubitMat}>
          <sphereGeometry args={[0.06, 16, 12]} />
        </mesh>
        <mesh position={[0, -1.6, 0]}>
          <sphereGeometry args={[0.06, 16, 12]} />
          <meshBasicMaterial color={PAL.spec} toneMapped={false} />
        </mesh>
        <group ref={arrow}>
          <mesh position={[0, 0.72, 0]}>
            <cylinderGeometry args={[0.025, 0.025, 1.44, 12]} />
            <meshBasicMaterial color={PAL.quantum} toneMapped={false} />
          </mesh>
          <mesh position={[0, 1.5, 0]}>
            <coneGeometry args={[0.08, 0.2, 16]} />
            <meshBasicMaterial color={PAL.quantum} toneMapped={false} />
          </mesh>
          <mesh position={[0, 1.6, 0]}>
            <sphereGeometry args={[0.07, 16, 12]} />
            <meshBasicMaterial color="#ffffff" toneMapped={false} />
          </mesh>
        </group>
      </group>

      {/* orbiting qubit rings */}
      <group ref={rings}>
        {[0, 1, 2].map((i) => (
          <group key={i} rotation={[0.6 + i * 0.7, i * 1.1, 0]}>
            <mesh>
              <torusGeometry args={[2.3 + i * 0.35, 0.01, 6, 128]} />
              <meshBasicMaterial color={i === 1 ? PAL.spec : PAL.iris} transparent opacity={0.5} toneMapped={false} />
            </mesh>
            {[0, Math.PI].map((a) => (
              <mesh key={a} position={[Math.cos(a) * (2.3 + i * 0.35), Math.sin(a) * (2.3 + i * 0.35), 0]} material={qubitMat}>
                <sphereGeometry args={[0.09, 16, 12]} />
              </mesh>
            ))}
          </group>
        ))}
      </group>

      {/* amplitude amplification bars */}
      <group ref={barGroup} position={[-1.1, 0.6, 2.0]} rotation={[0, -0.2, 0]}>
        {Array.from({ length: BARS }).map((_, i) => (
          <mesh key={i} ref={(m) => { bars.current[i] = m; }} position={[(i - (BARS - 1) / 2) * 0.32, -2.3, 0]}>
            <boxGeometry args={[0.2, 1, 0.2]} />
            <meshStandardMaterial
              color={i === MARKED ? PAL.quantum : PAL.classical}
              emissive={i === MARKED ? PAL.quantum : PAL.classical}
              emissiveIntensity={i === MARKED ? 1.4 : 0.5}
              toneMapped={false}
            />
          </mesh>
        ))}
        <mesh position={[0, -2.32, 0]}>
          <boxGeometry args={[2.8, 0.02, 0.5]} />
          <meshStandardMaterial color={PAL.graphite} metalness={0.6} roughness={0.4} />
        </mesh>
      </group>

      {/* entangled pair */}
      <mesh ref={pairA} material={qubitMat}>
        <sphereGeometry args={[0.14, 20, 14]} />
      </mesh>
      <mesh ref={pairB}>
        <sphereGeometry args={[0.14, 20, 14]} />
        <meshBasicMaterial color={PAL.spec} toneMapped={false} />
      </mesh>
      <primitive object={wave} />
    </group>
  );
}
