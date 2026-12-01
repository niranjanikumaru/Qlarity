import { OrbitControls } from "@react-three/drei";
import { Canvas } from "@react-three/fiber";
import { useMemo } from "react";
import * as THREE from "three";
import type { MonteCarloResult, StudioInputs } from "@/lib/sim/device";

/** 3D point cloud of sampled process corners (normalised by sigma), green pass / red fail. */
export default function PopulationOrbit({ result, inputs }: { result: MonteCarloResult; inputs: StudioInputs }) {
  const geo = useMemo(() => {
    const n = Math.min(1600, result.samples.length);
    const pos = new Float32Array(n * 3);
    const col = new Float32Array(n * 3);
    const pass = new THREE.Color("#34d399");
    const fail = new THREE.Color("#f05252");
    for (let i = 0; i < n; i++) {
      const s = result.samples[i]!;
      pos[i * 3] = (s.dL / Math.max(inputs.sigmaL, 1e-6)) * 0.7;
      pos[i * 3 + 1] = (s.dVth / Math.max(inputs.sigmaVth, 1e-6)) * 0.7;
      pos[i * 3 + 2] = (s.dTox / Math.max(inputs.sigmaTox, 1e-6)) * 0.7;
      const c = s.pass ? pass : fail;
      col.set([c.r, c.g, c.b], i * 3);
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    g.setAttribute("color", new THREE.BufferAttribute(col, 3));
    return g;
  }, [result, inputs]);

  return (
    <Canvas camera={{ position: [4.5, 3, 4.5], fov: 45 }} dpr={[1, 1.75]}>
      <color attach="background" args={["#0e131b"]} />
      <points geometry={geo}>
        <pointsMaterial size={0.07} vertexColors sizeAttenuation transparent opacity={0.9} />
      </points>
      <mesh>
        <boxGeometry args={[4.2, 4.2, 4.2]} />
        <meshBasicMaterial color="#7cc8e8" wireframe transparent opacity={0.08} />
      </mesh>
      <axesHelper args={[2.4]} />
      <OrbitControls autoRotate autoRotateSpeed={0.8} enablePan={false} enableZoom={false} />
    </Canvas>
  );
}
