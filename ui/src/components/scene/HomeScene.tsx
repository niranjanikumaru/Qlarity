import { Environment, Lightformer } from "@react-three/drei";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { ChipLab } from "./ChipLab";
import { FabStation } from "./FabStation";
import { PAL } from "./palette";
import { QuantumField } from "./QuantumField";
import { cameraKeys, sampleCamera, story } from "./story";

/** The single stepper: smooths scroll, then flies the camera along the story keyframes. */
function CameraRig({ onReady }: { onReady: () => void }) {
  const { camera, size } = useThree();
  const pos = useMemo(() => new THREE.Vector3(), []);
  const look = useMemo(() => new THREE.Vector3(), []);
  const keys = useMemo(() => {
    const aspect = size.width / Math.max(1, size.height);
    story.aspect = aspect;
    const wide = aspect > 1.1;
    return cameraKeys(wide ? 1 : 0, wide ? 1 : Math.min(1.9, 1.15 / aspect));
  }, [size.width, size.height]);
  const frames = useRef(0);

  useFrame((state, delta) => {
    const dt = Math.min(delta, 0.05);
    story.screens += (story.target - story.screens) * (1 - Math.exp(-5 * dt));
    sampleCamera(story.screens, keys, pos, look);
    // gentle handheld drift + pointer parallax
    const t = state.clock.elapsedTime;
    pos.x += Math.sin(t * 0.25) * 0.08 + state.pointer.x * 0.25;
    pos.y += Math.cos(t * 0.2) * 0.05 + state.pointer.y * 0.15;
    camera.position.copy(pos);
    camera.lookAt(look);
    if (++frames.current === 3) onReady();
  });
  return null;
}

export default function HomeScene() {
  const wrap = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onScroll = () => {
      story.target = window.scrollY / Math.max(1, window.innerHeight);
    };
    onScroll();
    story.screens = story.target;
    window.addEventListener("scroll", onScroll, { passive: true });
    // dev-only hook so automated checks can jump the camera without waiting for smoothing
    if (import.meta.env.DEV) (window as unknown as { __story: typeof story }).__story = story;
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  return (
    <div ref={wrap} className="pointer-events-none fixed inset-0 z-0" aria-hidden>
      <Canvas
        shadows="percentage"
        dpr={[1, 1.75]}
        camera={{ fov: 40, near: 0.1, far: 120, position: [0, 4, 8] }}
        gl={{ antialias: true, powerPreference: "high-performance" }}
      >
        <color attach="background" args={[PAL.bg]} />
        <fog attach="fog" args={[PAL.bg, 12, 34]} />
        <hemisphereLight args={["#b9d4ff", "#1b1f27", 0.55]} />
        <directionalLight
          position={[5, 9, 4]}
          intensity={2.2}
          castShadow
          shadow-mapSize={[1024, 1024]}
          shadow-camera-left={-6}
          shadow-camera-right={6}
          shadow-camera-top={6}
          shadow-camera-bottom={-6}
        />
        <pointLight position={[-4, 3, -3]} intensity={18} color={PAL.iris} distance={14} />
        <pointLight position={[7, 15, 3]} intensity={30} color={PAL.pearl} distance={14} />
        <pointLight position={[7, 25, 4]} intensity={25} color={PAL.quantum} distance={14} />
        <Environment resolution={256}>
          <Lightformer intensity={2.2} position={[0, 6, 0]} rotation-x={Math.PI / 2} scale={[12, 12, 1]} />
          <Lightformer intensity={1.0} color="#f2c6de" position={[-6, 2, 1]} rotation-y={Math.PI / 2} scale={[14, 2, 1]} />
          <Lightformer intensity={1.6} color="#7cc8e8" position={[6, 2, -1]} rotation-y={-Math.PI / 2} scale={[14, 2, 1]} />
          <Lightformer intensity={1.2} color="#f5d38a" position={[0, 2, -6]} scale={[10, 2, 1]} />
        </Environment>

        <CameraRig onReady={() => wrap.current?.setAttribute("data-scene-ready", "true")} />
        <FabStation />
        <ChipLab />
        <QuantumField />
      </Canvas>
    </div>
  );
}
