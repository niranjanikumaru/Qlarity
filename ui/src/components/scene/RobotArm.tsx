import { forwardRef, useImperativeHandle, useMemo, useRef } from "react";
import * as THREE from "three";
import { PAL } from "./palette";

export interface ArmHandle {
  /** Point the probe tip at a world position (relative to the arm's parent). */
  reach: (target: THREE.Vector3, laser: number) => void;
}

const H0 = 1.25; // shoulder height
const L1 = 2.0;
const L2 = 1.75;
const LP = 0.55; // probe length below wrist

interface Props {
  position: [number, number, number];
  accent: string;
}

/** Pearl-white 6-axis style probe arm driven by analytic two-link IK. */
export const RobotArm = forwardRef<ArmHandle, Props>(function RobotArm({ position, accent }, ref) {
  const yaw = useRef<THREE.Group>(null);
  const shoulder = useRef<THREE.Group>(null);
  const elbow = useRef<THREE.Group>(null);
  const wrist = useRef<THREE.Group>(null);
  const beam = useRef<THREE.Mesh>(null);
  const spot = useRef<THREE.Mesh>(null);
  const base = useMemo(() => new THREE.Vector3(...position), [position]);

  const mats = useMemo(
    () => ({
      shell: new THREE.MeshPhysicalMaterial({ color: PAL.pearl, roughness: 0.28, metalness: 0.05, clearcoat: 1, clearcoatRoughness: 0.15 }),
      joint: new THREE.MeshStandardMaterial({ color: PAL.graphite, roughness: 0.45, metalness: 0.6 }),
      accent: new THREE.MeshStandardMaterial({ color: accent, emissive: accent, emissiveIntensity: 2.2, toneMapped: false }),
      steel: new THREE.MeshStandardMaterial({ color: PAL.steel, roughness: 0.2, metalness: 1 }),
      beam: new THREE.MeshBasicMaterial({ color: accent, transparent: true, opacity: 0.8, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false }),
    }),
    [accent],
  );

  useImperativeHandle(ref, () => ({
    reach(target, laser) {
      if (!yaw.current || !shoulder.current || !elbow.current || !wrist.current) return;
      const dx = target.x - base.x;
      const dz = target.z - base.z;
      yaw.current.rotation.y = Math.atan2(-dz, dx);
      const d = Math.hypot(dx, dz);
      const dy = target.y + LP - (base.y + H0);
      const D = Math.min(Math.hypot(d, dy), L1 + L2 - 0.02);
      const a1 = Math.atan2(dy, d) + Math.acos(Math.min(1, (L1 * L1 + D * D - L2 * L2) / (2 * L1 * D)));
      const interior = Math.acos(Math.min(1, Math.max(-1, (L1 * L1 + L2 * L2 - D * D) / (2 * L1 * L2))));
      const bend = -(Math.PI - interior);
      shoulder.current.rotation.z = a1;
      elbow.current.rotation.z = bend;
      wrist.current.rotation.z = -(a1 + bend);
      if (beam.current && spot.current) {
        beam.current.visible = spot.current.visible = laser > 0.02;
        (beam.current.material as THREE.MeshBasicMaterial).opacity = 0.75 * laser;
        spot.current.scale.setScalar(0.6 + laser * 0.6);
      }
    },
  }));

  return (
    <group position={position}>
      {/* pedestal */}
      <mesh position={[0, 0.12, 0]} material={mats.joint} castShadow>
        <cylinderGeometry args={[0.55, 0.65, 0.24, 40]} />
      </mesh>
      <group ref={yaw}>
        <mesh position={[0, 0.65, 0]} material={mats.shell} castShadow>
          <cylinderGeometry args={[0.32, 0.42, 1.0, 40]} />
        </mesh>
        <mesh position={[0, 0.3, 0]} material={mats.accent}>
          <torusGeometry args={[0.43, 0.018, 8, 48]} />
        </mesh>
        <group ref={shoulder} position={[0, H0, 0]}>
          <mesh rotation={[Math.PI / 2, 0, 0]} material={mats.joint} castShadow>
            <cylinderGeometry args={[0.3, 0.3, 0.62, 32]} />
          </mesh>
          <mesh rotation={[Math.PI / 2, 0, 0]} position={[0, 0, 0.32]} material={mats.accent}>
            <torusGeometry args={[0.2, 0.02, 8, 32]} />
          </mesh>
          <mesh position={[L1 / 2, 0, 0]} rotation={[0, 0, Math.PI / 2]} material={mats.shell} castShadow>
            <capsuleGeometry args={[0.2, L1 - 0.3, 8, 24]} />
          </mesh>
          <group ref={elbow} position={[L1, 0, 0]}>
            <mesh rotation={[Math.PI / 2, 0, 0]} material={mats.joint} castShadow>
              <cylinderGeometry args={[0.22, 0.22, 0.48, 32]} />
            </mesh>
            <mesh position={[L2 / 2, 0, 0]} rotation={[0, 0, Math.PI / 2]} material={mats.shell} castShadow>
              <capsuleGeometry args={[0.15, L2 - 0.25, 8, 24]} />
            </mesh>
            <group ref={wrist} position={[L2, 0, 0]}>
              <mesh material={mats.joint}>
                <sphereGeometry args={[0.16, 24, 16]} />
              </mesh>
              <mesh position={[0, -0.22, 0]} material={mats.shell}>
                <cylinderGeometry args={[0.11, 0.13, 0.3, 24]} />
              </mesh>
              <mesh position={[0, -0.38, 0]} material={mats.accent}>
                <torusGeometry args={[0.1, 0.012, 8, 24]} />
              </mesh>
              <mesh position={[0, -LP + 0.06, 0]} material={mats.steel}>
                <coneGeometry args={[0.035, 0.24, 12]} />
              </mesh>
              {/* probe beam to wafer */}
              <mesh ref={beam} position={[0, -LP - 0.02, 0]} material={mats.beam}>
                <cylinderGeometry args={[0.006, 0.006, 0.08, 6]} />
              </mesh>
              <mesh ref={spot} position={[0, -LP, 0]} material={mats.beam}>
                <sphereGeometry args={[0.04, 12, 8]} />
              </mesh>
            </group>
          </group>
        </group>
      </group>
    </group>
  );
});
