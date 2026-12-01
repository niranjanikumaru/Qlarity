import { useFrame } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import * as THREE from "three";
import { deviationFor, healthScore, ioff, I_LIMIT_A, sweepValue, PARAMS, type ParamKind } from "@/lib/sim/device";
import { PAL } from "./palette";
import { CHIP_ORIGIN, CHIP_SPACING, range, SECTION, smooth, story } from "./story";
import { chipDieTexture } from "./textures";

const KINDS: ParamKind[] = ["Lg", "Tox", "Vth"];
const ELECTRONS = 90;
const cPass = new THREE.Color(PAL.pass);
const cFail = new THREE.Color(PAL.fail);
const cSpec = new THREE.Color(PAL.spec);
const tmpC = new THREE.Color();
const tmpM = new THREE.Matrix4();
const tmpQ = new THREE.Quaternion();
const tmpV = new THREE.Vector3();
const tmpS = new THREE.Vector3();

function healthColor(h: number, out: THREE.Color) {
  if (h > 0.5) return out.copy(cSpec).lerp(cPass, (h - 0.5) * 2);
  return out.copy(cFail).lerp(cSpec, h * 2);
}

function Chip({ kind, index }: { kind: ParamKind; index: number }) {
  const root = useRef<THREE.Group>(null);
  const transistor = useRef<THREE.Group>(null);
  const gate = useRef<THREE.Mesh>(null);
  const oxide = useRef<THREE.Mesh>(null);
  const fins = useMemo(
    () => new THREE.MeshPhysicalMaterial({ color: "#6c8fb0", roughness: 0.3, metalness: 0.2, emissive: PAL.pass, emissiveIntensity: 0.2 }),
    [],
  );
  const halo = useRef<THREE.MeshBasicMaterial>(null);
  const electrons = useRef<THREE.InstancedMesh>(null);
  const gateMat = useRef<THREE.MeshPhysicalMaterial>(null);
  const dieTex = useMemo(() => chipDieTexture(index + 3), [index]);
  const seeds = useMemo(
    () => Array.from({ length: ELECTRONS }, (_, i) => ({ fin: i % 3, off: (i * 0.618) % 1, jit: ((i * 7919) % 100) / 100 })),
    [],
  );
  const pins = useMemo(() => {
    const out: [number, number][] = [];
    for (let i = 0; i < 12; i++) {
      const p = -1.1 + (i / 11) * 2.2;
      out.push([p, 1.32], [p, -1.32], [1.32, p], [-1.32, p]);
    }
    return out;
  }, []);

  useFrame(() => {
    const s = story.screens;
    const sec = SECTION.chipLg + index;
    // chips assemble as the lifted die arrives, then stay on stage
    const appear = smooth(range(s, SECTION.lift + 0.35 + index * 0.12, SECTION.lift + 0.95 + index * 0.12));
    if (!root.current) return;
    root.current.visible = appear > 0.001 && s < SECTION.quantum + 0.8;
    if (!root.current.visible) return;
    root.current.scale.setScalar(0.6 + appear * 0.4);
    root.current.position.y = (1 - appear) * -2;

    const tNow = performance.now() / 1000;
    const val = sweepValue(kind, tNow);
    const dev = deviationFor(kind, val);
    const h = healthScore(dev);
    healthColor(h, tmpC);
    const focus = 1 - Math.min(1, Math.abs(s - sec));

    if (transistor.current) {
      transistor.current.rotation.y = -0.55 + Math.sin(tNow * 0.3 + index) * 0.25;
      transistor.current.position.y = 1.3 + Math.sin(tNow * 0.8 + index) * 0.06 + focus * 0.15;
    }
    if (gate.current) {
      const lg = kind === "Lg" ? 0.36 * (1 + (val / PARAMS.Lg.nominal) * 5) : 0.36;
      gate.current.scale.x = lg / 0.36;
      if (oxide.current) {
        const tox = kind === "Tox" ? 0.02 * (1 + (val / PARAMS.Tox.nominal) * 9) : 0.02;
        oxide.current.scale.set((lg + tox * 2) / 0.4, 1, 1);
      }
    }
    if (gateMat.current) {
      gateMat.current.emissive.copy(tmpC);
      gateMat.current.emissiveIntensity = kind === "Vth" ? 0.25 + (1 - h) * 1.2 : 0.35;
    }
    fins.emissive.copy(tmpC);
    fins.emissiveIntensity = 0.15 + (1 - h) * 0.9;
    if (halo.current) {
      halo.current.color.copy(tmpC);
      halo.current.opacity = 0.35 + focus * 0.45;
    }

    // leakage electrons: more and faster as Ioff climbs toward / past the limit
    const ratio = ioff(dev) / I_LIMIT_A;
    const visibleFrac = Math.min(1, 0.12 + ratio * 0.45);
    const speed = 0.25 + Math.min(2.5, ratio) * 0.5;
    const im = electrons.current;
    if (im) {
      for (let i = 0; i < ELECTRONS; i++) {
        const e = seeds[i]!;
        const on = e.jit < visibleFrac;
        const u = (e.off + tNow * speed * (0.8 + e.jit * 0.4)) % 1;
        tmpV.set(-0.85 + u * 1.7, 0.44 + Math.sin(u * 20 + e.jit * 6) * 0.03, (e.fin - 1) * 0.3 + (e.jit - 0.5) * 0.05);
        tmpS.setScalar(on ? 1 : 0.0001);
        tmpM.compose(tmpV, tmpQ, tmpS);
        im.setMatrixAt(i, tmpM);
        im.setColorAt(i, tmpC);
      }
      im.instanceMatrix.needsUpdate = true;
      if (im.instanceColor) im.instanceColor.needsUpdate = true;
    }
  });

  const pos: [number, number, number] = [CHIP_ORIGIN.x + index * CHIP_SPACING, CHIP_ORIGIN.y, CHIP_ORIGIN.z];

  return (
    <group position={pos}>
      <group ref={root}>
        {/* halo ring */}
        <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.12, 0]}>
          <ringGeometry args={[1.95, 2.05, 96]} />
          <meshBasicMaterial ref={halo} transparent opacity={0.5} toneMapped={false} />
        </mesh>
        {/* package substrate */}
        <mesh castShadow>
          <boxGeometry args={[2.6, 0.18, 2.6]} />
          <meshStandardMaterial color="#1a2a26" roughness={0.6} metalness={0.3} />
        </mesh>
        {pins.map(([x, z], i) => (
          <mesh key={i} position={[x, -0.02, z]}>
            <boxGeometry args={[Math.abs(z) > 1.3 ? 0.08 : 0.18, 0.05, Math.abs(z) > 1.3 ? 0.18 : 0.08]} />
            <meshStandardMaterial color={PAL.gold} metalness={1} roughness={0.25} />
          </mesh>
        ))}
        {/* die */}
        <mesh position={[0, 0.14, 0]} castShadow>
          <boxGeometry args={[1.7, 0.1, 1.7]} />
          <meshPhysicalMaterial map={dieTex} metalness={0.6} roughness={0.25} iridescence={0.8} iridescenceIOR={1.45} clearcoat={1} />
        </mesh>

        {/* enlarged FinFET hovering above the die */}
        <group ref={transistor} position={[0, 1.3, 0]} scale={1.55}>
          <mesh position={[0, 0, 0]}>
            <boxGeometry args={[1.8, 0.2, 1.1]} />
            <meshStandardMaterial color="#39414f" roughness={0.5} metalness={0.4} />
          </mesh>
          {[-0.3, 0, 0.3].map((z) => (
            <mesh key={z} position={[0, 0.25, z]} material={fins}>
              <boxGeometry args={[1.7, 0.3, 0.1]} />
            </mesh>
          ))}
          {/* gate oxide shell */}
          <mesh ref={oxide} position={[0, 0.38, 0]}>
            <boxGeometry args={[0.4, 0.44, 1.05]} />
            <meshBasicMaterial color={PAL.spec} transparent opacity={0.16} depthWrite={false} />
          </mesh>
          {/* metal gate */}
          <mesh ref={gate} position={[0, 0.4, 0]}>
            <boxGeometry args={[0.36, 0.48, 1.02]} />
            <meshPhysicalMaterial ref={gateMat} color="#c9cfd8" metalness={1} roughness={0.2} emissive={PAL.pass} emissiveIntensity={0.3} />
          </mesh>
          {/* source / drain */}
          {[-0.72, 0.72].map((x) => (
            <group key={x} position={[x, 0.32, 0]}>
              <mesh>
                <boxGeometry args={[0.3, 0.32, 0.98]} />
                <meshStandardMaterial color="#2c3442" metalness={0.8} roughness={0.3} />
              </mesh>
              {[-0.3, 0, 0.3].map((z) => (
                <mesh key={z} position={[0, 0.22, z]}>
                  <cylinderGeometry args={[0.045, 0.045, 0.14, 12]} />
                  <meshStandardMaterial color={PAL.gold} metalness={1} roughness={0.2} />
                </mesh>
              ))}
            </group>
          ))}
          <instancedMesh ref={electrons} args={[undefined, undefined, ELECTRONS]}>
            <sphereGeometry args={[0.036, 10, 8]} />
            <meshBasicMaterial toneMapped={false} />
          </instancedMesh>
        </group>
      </group>
    </group>
  );
}

export function ChipLab() {
  return (
    <>
      {KINDS.map((k, i) => (
        <Chip key={k} kind={k} index={i} />
      ))}
    </>
  );
}
