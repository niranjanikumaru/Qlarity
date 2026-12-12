import { useFrame } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import * as THREE from "three";
import { PAL } from "./palette";
import { RobotArm, type ArmHandle } from "./RobotArm";
import { range, smooth, story, window01, SECTION, CHIP_ORIGIN } from "./story";
import { floorTexture, waferTexture } from "./textures";
import { buildDies, DIE_PITCH, WAFER_R } from "./waferPattern";

const WAFER_Y = 0.62;
const ARM_BASES: [number, number, number][] = [
  [-3.7, 0, -1.5],
  [3.8, 0, 0.9],
];

const cPass = new THREE.Color(PAL.pass);
const cFail = new THREE.Color(PAL.fail);
const cPat = new THREE.Color(PAL.patterned);
const cHot = new THREE.Color("#ffffff");
const tmpM = new THREE.Matrix4();
const tmpC = new THREE.Color();
const tmpV = new THREE.Vector3();
const tmpQ = new THREE.Quaternion();
const tmpS = new THREE.Vector3();

export function FabStation() {
  const dies = useMemo(() => buildDies(), []);
  const byArm = useMemo(() => [dies.filter((d) => d.arm === 0), dies.filter((d) => d.arm === 1)] as const, [dies]);
  const waferTex = useMemo(() => waferTexture(), []);
  const floorTex = useMemo(() => floorTexture(), []);

  const group = useRef<THREE.Group>(null);
  const waferGroup = useRef<THREE.Group>(null);
  const inst = useRef<THREE.InstancedMesh>(null);
  const arms = [useRef<ArmHandle>(null), useRef<ArmHandle>(null)];
  const carriage = useRef<THREE.Group>(null);
  const lithoBeam = useRef<THREE.Mesh>(null);
  const lithoSheet = useRef<THREE.Mesh>(null);
  const lifter = useRef<THREE.Mesh>(null);
  const ringGlow = useRef<THREE.MeshBasicMaterial>(null);

  const targets = useMemo(() => [new THREE.Vector3(), new THREE.Vector3()], []);
  const park = useMemo(() => ARM_BASES.map(([x, , z]) => new THREE.Vector3(x * 0.55, 2.4, z * 0.6)), []);

  useFrame((state) => {
    const s = story.screens;
    const t = state.clock.elapsedTime;
    if (group.current) group.current.visible = s < SECTION.lift + 1.4;
    if (!group.current?.visible) return;

    // --- litho: gantry carriage sweeps across the wafer during section 1
    const lithoU = range(s, SECTION.litho - 0.45, SECTION.litho + 0.55);
    const lithoOn = window01(s, SECTION.litho - 0.4, SECTION.litho + 0.55, 0.15);
    const sweepX = -WAFER_R * 1.05 + lithoU * WAFER_R * 2.1;
    if (carriage.current) carriage.current.position.x = THREE.MathUtils.lerp(-3.6, sweepX, Math.min(1, lithoOn * 3));
    if (lithoBeam.current) {
      lithoBeam.current.visible = lithoOn > 0.02;
      (lithoBeam.current.material as THREE.MeshBasicMaterial).opacity = lithoOn * (0.75 + 0.25 * Math.sin(t * 30));
    }
    if (lithoSheet.current) {
      lithoSheet.current.visible = lithoOn > 0.02;
      lithoSheet.current.position.x = sweepX;
      (lithoSheet.current.material as THREE.MeshBasicMaterial).opacity = lithoOn * 0.35;
    }

    // --- probe: arms walk serpentine routes during section 2
    const probeU = range(s, SECTION.probe - 0.45, SECTION.probe + 0.55);
    const probeW = window01(s, SECTION.probe - 0.45, SECTION.probe + 0.55, 0.25);
    const heroW = 1 - range(s, SECTION.hero + 0.35, SECTION.hero + 0.85);
    for (let a = 0; a < 2; a++) {
      const list = byArm[a]!;
      const f = probeU * (list.length - 1);
      const i = Math.floor(f);
      const frac = f - i;
      const d0 = list[Math.min(i, list.length - 1)]!;
      const d1 = list[Math.min(i + 1, list.length - 1)]!;
      const k = smooth(Math.min(1, frac * 1.6));
      const hop = Math.max(0, Math.sin(frac * Math.PI)) * 0.14;
      const probeTarget = tmpV.set(
        THREE.MathUtils.lerp(d0.x, d1.x, k),
        WAFER_Y + 0.03 + hop,
        THREE.MathUtils.lerp(d0.z, d1.z, k),
      );
      // hero idle: slow lissajous over the wafer
      const ph = t * 0.35 + a * 2.1;
      const hx = Math.cos(ph) * 0.9 + (a === 0 ? -0.5 : 0.5);
      const hz = Math.sin(ph * 1.3) * 0.8;
      const tgt = targets[a]!;
      tgt.copy(park[a]!);
      tgt.lerp(tmpS.set(hx, WAFER_Y + 0.25 + Math.sin(t * 1.7 + a) * 0.08, hz), heroW);
      tgt.lerp(probeTarget, probeW);
      arms[a]!.current?.reach(tgt, Math.max(probeW * (1 - hop * 5), heroW * 0.6));
    }

    // --- dies: patterned by litho sweep, then coloured by probe result
    const im = inst.current;
    if (im) {
      const mapGlow = window01(s, SECTION.map - 0.3, SECTION.lift + 0.2, 0.3);
      for (let i = 0; i < dies.length; i++) {
        const d = dies[i]!;
        const patterned = lithoU >= d.patternT - 0.001 || s > SECTION.probe ? 1 : 0;
        const probed = probeU > d.probeT || s > SECTION.map ? 1 : 0;
        const fresh = probeU - d.probeT;
        const scale = patterned ? 1 : 0.0001;
        tmpC.copy(cPat);
        if (probed) {
          tmpC.copy(d.pass ? cPass : cFail);
          if (fresh > 0 && fresh < 0.04 && s < SECTION.map) tmpC.lerp(cHot, 1 - fresh / 0.04);
          tmpC.multiplyScalar(0.55 + mapGlow * 0.6);
        } else if (patterned) {
          const near = Math.abs(sweepX - d.x) < 0.15 && lithoOn > 0.1;
          if (near) tmpC.lerp(cHot, 0.6);
        }
        tmpQ.identity();
        tmpS.set(scale, 1, scale);
        tmpM.compose(tmpV.set(d.x, 0.012, d.z), tmpQ, tmpS);
        im.setMatrixAt(i, tmpM);
        im.setColorAt(i, tmpC);
      }
      im.instanceMatrix.needsUpdate = true;
      if (im.instanceColor) im.instanceColor.needsUpdate = true;
    }

    // --- wafer slow spin during map, chuck ring glow
    if (waferGroup.current) {
      const spin = range(s, SECTION.map - 0.4, SECTION.lift + 0.5);
      waferGroup.current.rotation.y = spin * 0.6;
    }
    if (ringGlow.current) ringGlow.current.opacity = 0.35 + 0.25 * Math.sin(t * 2) + probeW * 0.3;

    // --- lift: the centre die rises toward the chip lab
    if (lifter.current) {
      const u = smooth(range(s, SECTION.lift - 0.4, SECTION.lift + 0.85));
      lifter.current.visible = u > 0.001 && u < 0.999;
      lifter.current.position.set(0, THREE.MathUtils.lerp(WAFER_Y + 0.05, CHIP_ORIGIN.y - 0.6, u), 0);
      lifter.current.scale.setScalar(1 + u * 9);
      lifter.current.rotation.y = u * Math.PI * 2;
      lifter.current.rotation.x = Math.sin(u * Math.PI) * 0.5;
    }
  });

  return (
    <group ref={group}>
      {/* floor */}
      <mesh rotation={[-Math.PI / 2, 0, 0]} receiveShadow>
        <planeGeometry args={[120, 120]} />
        <meshStandardMaterial map={floorTex} roughness={0.8} metalness={0.2} />
      </mesh>

      {/* chuck */}
      <mesh position={[0, 0.18, 0]} castShadow receiveShadow>
        <cylinderGeometry args={[2.9, 3.1, 0.36, 72]} />
        <meshStandardMaterial color={PAL.graphite} roughness={0.35} metalness={0.8} />
      </mesh>
      <mesh position={[0, 0.45, 0]} castShadow receiveShadow>
        <cylinderGeometry args={[2.55, 2.7, 0.22, 72]} />
        <meshPhysicalMaterial color="#c3cad6" roughness={0.18} metalness={1} clearcoat={0.6} />
      </mesh>
      <mesh position={[0, 0.565, 0]} rotation={[-Math.PI / 2, 0, 0]}>
        <ringGeometry args={[2.32, 2.45, 96]} />
        <meshBasicMaterial ref={ringGlow} color={PAL.iris} transparent opacity={0.5} toneMapped={false} />
      </mesh>

      {/* wafer */}
      <group ref={waferGroup} position={[0, WAFER_Y, 0]}>
        <mesh rotation={[-Math.PI / 2, 0, 0]} receiveShadow>
          <circleGeometry args={[WAFER_R, 128]} />
          <meshPhysicalMaterial
            map={waferTex}
            roughness={0.12}
            metalness={0.75}
            iridescence={1}
            iridescenceIOR={1.6}
            clearcoat={1}
            clearcoatRoughness={0.05}
          />
        </mesh>
        <instancedMesh ref={inst} args={[undefined, undefined, dies.length]}>
          <boxGeometry args={[DIE_PITCH * 0.84, 0.012, DIE_PITCH * 0.84]} />
          <meshBasicMaterial transparent opacity={0.88} toneMapped={false} />
        </instancedMesh>
      </group>

      {/* overhead litho gantry */}
      <group position={[0, 0, 0]}>
        {[-3.3, 3.3].map((x) => (
          <mesh key={x} position={[x, 1.9, -2.6]} castShadow>
            <boxGeometry args={[0.35, 3.8, 0.35]} />
            <meshPhysicalMaterial color={PAL.pearl} roughness={0.3} clearcoat={1} />
          </mesh>
        ))}
        <mesh position={[0, 3.75, -2.6]} castShadow>
          <boxGeometry args={[7.2, 0.32, 0.42]} />
          <meshPhysicalMaterial color={PAL.pearl} roughness={0.3} clearcoat={1} />
        </mesh>
        <group ref={carriage} position={[-3.6, 3.75, -2.6]}>
          <mesh position={[0, 0, 0.35]} castShadow>
            <boxGeometry args={[0.7, 0.55, 0.4]} />
            <meshStandardMaterial color={PAL.graphite} metalness={0.7} roughness={0.35} />
          </mesh>
          {/* boom reaching over wafer */}
          <mesh position={[0, -0.1, 1.55]} castShadow>
            <boxGeometry args={[0.3, 0.22, 2.4]} />
            <meshPhysicalMaterial color={PAL.pearl} roughness={0.3} clearcoat={1} />
          </mesh>
          <mesh position={[0, -0.55, 2.6]} castShadow>
            <boxGeometry args={[0.42, 0.75, 0.42]} />
            <meshStandardMaterial color={PAL.graphite} metalness={0.7} roughness={0.3} />
          </mesh>
          <mesh position={[0, -0.95, 2.6]}>
            <cylinderGeometry args={[0.12, 0.16, 0.12, 24]} />
            <meshStandardMaterial color={PAL.spec} emissive={PAL.spec} emissiveIntensity={2} toneMapped={false} />
          </mesh>
          <mesh ref={lithoBeam} position={[0, -2.0, 2.6]}>
            <cylinderGeometry args={[0.02, 0.09, 2.0, 16, 1, true]} />
            <meshBasicMaterial color={PAL.spec} transparent opacity={0.8} blending={THREE.AdditiveBlending} depthWrite={false} toneMapped={false} side={THREE.DoubleSide} />
          </mesh>
        </group>
        {/* exposure slit glowing on wafer */}
        <mesh ref={lithoSheet} position={[0, WAFER_Y + 0.02, 0]} rotation={[-Math.PI / 2, 0, 0]}>
          <planeGeometry args={[0.12, WAFER_R * 2]} />
          <meshBasicMaterial color={PAL.spec} transparent opacity={0.3} blending={THREE.AdditiveBlending} depthWrite={false} toneMapped={false} />
        </mesh>
      </group>

      {/* probe arms */}
      <RobotArm ref={arms[0]} position={ARM_BASES[0]!} accent={PAL.quantum} />
      <RobotArm ref={arms[1]} position={ARM_BASES[1]!} accent={PAL.iris} />

      {/* the die that rises into the chip lab */}
      <mesh ref={lifter} visible={false}>
        <boxGeometry args={[DIE_PITCH * 0.84, 0.02, DIE_PITCH * 0.84]} />
        <meshPhysicalMaterial color="#2a3550" metalness={0.8} roughness={0.2} iridescence={1} iridescenceIOR={1.5} emissive={PAL.pass} emissiveIntensity={0.3} />
      </mesh>
    </group>
  );
}
