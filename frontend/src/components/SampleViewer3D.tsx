/**
 * 3D sample viewer: one glass tube per report date in a frosted rack.
 * Liquid height = results recorded on that date (same data as the flat rack, via computeSamples).
 * Tubes drop in and fill, the rack sways gently for a few seconds, then the scene rests.
 * Drag to turn (mouse / pen only); zoom and fit are buttons so the mouse wheel keeps scrolling the page.
 * Renders on demand: no frames are drawn while nothing moves.
 */
import React, { useEffect, useMemo, useRef, useState } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";
import { Maximize2, Minus, Plus } from "lucide-react";
import { useReducedMotion } from "motion/react";
import type { LongitudinalSnapshot } from "../types";
import { computeSamples, prettyDate, type Sample } from "./SampleRack";

// Tube geometry (scene units). The tube's bottom sits at y = 0.
const R = 0.3; // glass radius
const H = 2.3; // straight glass length above the round bottom
const CAP_H = 0.34;
const SPACING = 0.95;
const TARGET = new THREE.Vector3(0, 1.3, 0);
const HOME = new THREE.Vector3(0, 1.75, 8.8);
const MIN_DIST = 5.2;
const MAX_DIST = 12;
const INTRO_SECONDS = 11; // drop + fill + gentle sway, then the scene stops rendering

const LIQUID = ["#7cbdd6", "#5ea6cb", "#4f8dbb", "#3d6f99"];

const clamp01 = (v: number) => Math.min(1, Math.max(0, v));
/** Frame-rate independent easing factor: same feel at 30, 60 or 120 fps. */
const ease = (rate: number, delta: number) => 1 - Math.exp(-rate * Math.min(delta, 0.1));
const easeOutCubic = (k: number) => 1 - Math.pow(1 - k, 3);
const easeOutBack = (k: number) => {
  const c1 = 1.4;
  const c3 = c1 + 1;
  return 1 + c3 * Math.pow(k - 1, 3) + c1 * Math.pow(k - 1, 2);
};

export interface ViewApi {
  zoom: (direction: 1 | -1) => void;
  fit: () => void;
}

/** Image-based lighting built locally (no HDR download). */
const LocalEnvironment: React.FC = () => {
  const { gl, scene } = useThree();
  useEffect(() => {
    const pmrem = new THREE.PMREMGenerator(gl);
    const env = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
    scene.environment = env;
    return () => {
      scene.environment = null;
      env.dispose();
      pmrem.dispose();
    };
  }, [gl, scene]);
  return null;
};

/** Orbit (drag) for fine pointers, plus button-driven zoom and fit. */
const CameraRig: React.FC<{ apiRef: React.MutableRefObject<ViewApi | null>; onInteract: () => void }> = ({
  apiRef,
  onInteract,
}) => {
  const { camera, gl, invalidate } = useThree();
  const goal = useRef<THREE.Vector3 | null>(null);
  const coarse = useMemo(() => window.matchMedia("(pointer: coarse)").matches, []);

  const controls = useMemo(() => {
    // On touch screens there is no orbit, so the canvas never captures page scrolling.
    if (coarse) return null;
    const c = new OrbitControls(camera, gl.domElement);
    c.enableZoom = false;
    c.enablePan = false;
    c.enableDamping = true;
    c.dampingFactor = 0.08;
    c.rotateSpeed = 0.7;
    c.minPolarAngle = 0.95;
    c.maxPolarAngle = 1.72;
    c.minAzimuthAngle = -1.05;
    c.maxAzimuthAngle = 1.05;
    c.target.copy(TARGET);
    c.update();
    return c;
  }, [camera, gl, coarse]);

  useEffect(() => {
    camera.lookAt(TARGET);
    if (!controls) return;
    const onChange = () => invalidate();
    const onStart = () => {
      goal.current = null;
      onInteract();
    };
    controls.addEventListener("change", onChange);
    controls.addEventListener("start", onStart);
    return () => {
      controls.removeEventListener("change", onChange);
      controls.removeEventListener("start", onStart);
      controls.dispose();
    };
  }, [controls, camera, invalidate, onInteract]);

  useEffect(() => {
    apiRef.current = {
      zoom: (direction) => {
        // Chain quick clicks: step from where the camera is heading, not where it is now.
        const dir = (goal.current ?? camera.position).clone().sub(TARGET);
        const dist = Math.min(MAX_DIST, Math.max(MIN_DIST, dir.length() * (direction > 0 ? 0.82 : 1.22)));
        goal.current = TARGET.clone().add(dir.setLength(dist));
        onInteract();
        invalidate();
      },
      fit: () => {
        goal.current = HOME.clone();
        invalidate();
      },
    };
    return () => {
      apiRef.current = null;
    };
  }, [apiRef, camera, invalidate, onInteract]);

  useFrame((_, delta) => {
    let moving = false;
    if (goal.current) {
      camera.position.lerp(goal.current, ease(9, delta));
      if (camera.position.distanceTo(goal.current) < 0.002) {
        camera.position.copy(goal.current);
        goal.current = null;
      }
      moving = true;
    }
    if (controls) {
      if (controls.update()) moving = true;
    } else {
      camera.lookAt(TARGET);
    }
    if (moving) invalidate();
  });

  return null;
};

/** Diagonal stripes for a date that only appears in a later report's trend column. */
const makeStripeTexture = () => {
  const c = document.createElement("canvas");
  c.width = c.height = 64;
  const g = c.getContext("2d")!;
  g.fillStyle = "#dcebf1";
  g.fillRect(0, 0, 64, 64);
  g.strokeStyle = "#7fa9c2";
  g.lineWidth = 12;
  for (let x = -64; x <= 128; x += 32) {
    g.beginPath();
    g.moveTo(x, 64);
    g.lineTo(x + 64, 0);
    g.stroke();
  }
  const t = new THREE.CanvasTexture(c);
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.repeat.set(2, 5);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
};

/** Soft round shadow under the rack. */
const makeShadowTexture = () => {
  const c = document.createElement("canvas");
  c.width = c.height = 128;
  const g = c.getContext("2d")!;
  const grad = g.createRadialGradient(64, 64, 0, 64, 64, 64);
  grad.addColorStop(0, "rgba(53,93,128,0.38)");
  grad.addColorStop(1, "rgba(53,93,128,0)");
  g.fillStyle = grad;
  g.fillRect(0, 0, 128, 128);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
};

interface TubeProps {
  sample: Sample | null; // null = empty placeholder tube
  index: number;
  x: number;
  selected: boolean;
  startTime: React.MutableRefObject<number | null>;
  reduced: boolean;
  stripes: THREE.Texture;
  onSelect: (i: number) => void;
}

const Tube: React.FC<TubeProps> = ({ sample, index, x, selected, startTime, reduced, stripes, onSelect }) => {
  const group = useRef<THREE.Group>(null);
  const column = useRef<THREE.Mesh>(null);
  const bulb = useRef<THREE.Mesh>(null);
  const lift = useRef(0);
  const { invalidate } = useThree();

  const ghost = sample === null;
  const color = sample?.color ?? "#b2b5b7";
  // Liquid a step deeper than the cap so it reads through the glass.
  const liquid = LIQUID[index % LIQUID.length];
  const fillTarget = sample ? Math.max(0.12, sample.fill) * H * 0.84 : 0;

  const glassMat = useMemo(
    () =>
      // Plain see-through glass with a clear coat. Transmission looks gray on a see-through canvas
      // and costs an extra render pass, so it is not used.
      new THREE.MeshPhysicalMaterial({
        color: "#eef6f9",
        roughness: 0.05,
        metalness: 0,
        clearcoat: 1,
        clearcoatRoughness: 0.04,
        envMapIntensity: 1.4,
        transparent: true,
        opacity: ghost ? 0.14 : 0.2,
        depthWrite: false,
        side: THREE.DoubleSide,
      }),
    [ghost]
  );
  const liquidMat = useMemo(
    () =>
      new THREE.MeshPhysicalMaterial({
        color: sample?.restatementOnly ? "#ffffff" : liquid,
        roughness: 0.3,
        clearcoat: 0.8,
        clearcoatRoughness: 0.18,
        envMapIntensity: 0.9,
        map: sample?.restatementOnly ? stripes : null,
      }),
    [liquid, sample?.restatementOnly, stripes]
  );
  const capMat = useMemo(
    () =>
      new THREE.MeshStandardMaterial({
        color,
        roughness: 0.38,
        metalness: 0.05,
        transparent: ghost || !!sample?.restatementOnly,
        opacity: ghost ? 0.25 : sample?.restatementOnly ? 0.4 : 1,
        emissive: new THREE.Color(color),
        emissiveIntensity: 0,
      }),
    [color, ghost, sample?.restatementOnly]
  );
  useEffect(
    () => () => {
      glassMat.dispose();
      liquidMat.dispose();
      capMat.dispose();
    },
    [glassMat, liquidMat, capMat]
  );

  // A selection change has to wake the on-demand render loop.
  useEffect(() => {
    capMat.emissiveIntensity = selected ? 0.28 : 0;
    invalidate();
  }, [selected, capMat, invalidate]);

  useFrame((state, delta) => {
    if (!group.current || !column.current || !bulb.current) return;
    if (startTime.current === null) startTime.current = state.clock.elapsedTime;
    const t = state.clock.elapsedTime - startTime.current;

    const dropK = reduced ? 1 : clamp01((t - (0.1 + index * 0.12)) / 0.9);
    const dropY = (1 - easeOutBack(dropK)) * 3.4;
    const liftTarget = selected ? 0.22 : 0;
    lift.current += (liftTarget - lift.current) * ease(11, delta);
    group.current.position.y = dropY + lift.current;

    const fillK = reduced ? 1 : easeOutCubic(clamp01((t - (0.75 + index * 0.12)) / 1.3));
    column.current.scale.y = Math.max(0.0001, fillK * fillTarget);
    const bulbScale = fillTarget > 0 ? Math.min(1, fillK * 5) : 0.0001;
    bulb.current.scale.setScalar(Math.max(0.0001, bulbScale));

    if (Math.abs(liftTarget - lift.current) > 0.001) invalidate();
  });

  // Liquid column geometry: unit height with its base at y = 0, scaled to the fill level.
  const columnGeo = useMemo(() => {
    const g = new THREE.CylinderGeometry(R * 0.84, R * 0.84, 1, 40);
    g.translate(0, 0.5, 0);
    return g;
  }, []);
  useEffect(() => () => columnGeo.dispose(), [columnGeo]);

  const interactive = !ghost;
  return (
    <group
      ref={group}
      position={[x, 0, 0]}
      onClick={
        interactive
          ? (e) => {
              e.stopPropagation();
              onSelect(index);
            }
          : undefined
      }
      onPointerOver={interactive ? () => (document.body.style.cursor = "pointer") : undefined}
      onPointerOut={interactive ? () => (document.body.style.cursor = "") : undefined}
    >
      {/* glass: straight wall + round bottom */}
      <mesh position={[0, R + H / 2, 0]} material={glassMat} renderOrder={2}>
        <cylinderGeometry args={[R, R, H, 48, 1, true]} />
      </mesh>
      <mesh position={[0, R, 0]} material={glassMat} renderOrder={2}>
        <sphereGeometry args={[R, 48, 24, 0, Math.PI * 2, Math.PI / 2, Math.PI / 2]} />
      </mesh>
      {/* liquid */}
      <mesh ref={bulb} position={[0, R, 0]} material={liquidMat}>
        <sphereGeometry args={[R * 0.84, 40, 20, 0, Math.PI * 2, Math.PI / 2, Math.PI / 2]} />
      </mesh>
      <mesh ref={column} position={[0, R, 0]} geometry={columnGeo} material={liquidMat} />
      {/* cap */}
      <mesh position={[0, R + H + CAP_H / 2 - 0.05, 0]} material={capMat}>
        <cylinderGeometry args={[R * 1.15, R * 1.15, CAP_H, 28]} />
      </mesh>
      <mesh position={[0, R + H + CAP_H - 0.04, 0]} material={capMat}>
        <cylinderGeometry args={[R * 0.9, R * 1.15, 0.06, 28]} />
      </mesh>
    </group>
  );
};

const RackScene: React.FC<{
  samples: Sample[];
  selected: number;
  reduced: boolean;
  swayStopped: React.MutableRefObject<boolean>;
  onSelect: (i: number) => void;
}> = ({ samples, selected, reduced, swayStopped, onSelect }) => {
  const rack = useRef<THREE.Group>(null);
  const startTime = useRef<number | null>(null);
  const { invalidate } = useThree();
  const aspect = useThree((st) => st.size.width / Math.max(1, st.size.height));
  const stripes = useMemo(makeStripeTexture, []);
  const shadow = useMemo(makeShadowTexture, []);
  useEffect(
    () => () => {
      stripes.dispose();
      shadow.dispose();
    },
    [stripes, shadow]
  );

  const empty = samples.length === 0;
  const count = empty ? 4 : samples.length;
  const width = (count - 1) * SPACING + 0.9;
  // Fit the rack to the scene width, and shrink it on narrow canvases so the zoom buttons stay clear.
  const scale = Math.min(1, 4.8 / width) * Math.min(1, aspect / 1.12);

  // New data replays the intro.
  useEffect(() => {
    startTime.current = null;
    swayStopped.current = false;
    invalidate();
  }, [samples, invalidate, swayStopped]);

  const collarGeo = useMemo(() => new RoundedBoxGeometry(width, 0.26, 1.0, 4, 0.11), [width]);
  const baseGeo = useMemo(() => new RoundedBoxGeometry(width + 0.2, 0.16, 1.15, 4, 0.07), [width]);
  useEffect(
    () => () => {
      collarGeo.dispose();
      baseGeo.dispose();
    },
    [collarGeo, baseGeo]
  );

  useFrame((state, delta) => {
    if (startTime.current === null) return;
    const t = state.clock.elapsedTime - startTime.current;
    if (rack.current) {
      const envelope = reduced || swayStopped.current ? 0 : clamp01(t / 2) * clamp01((INTRO_SECONDS - t) / 3);
      const sway = Math.sin(t * 0.55) * 0.34 * envelope;
      rack.current.rotation.y += (sway - rack.current.rotation.y) * ease(5, delta);
      if (Math.abs(sway - rack.current.rotation.y) > 0.0005) invalidate();
    }
    if (!reduced && t < INTRO_SECONDS) invalidate();
  });

  return (
    <group ref={rack} scale={scale} position={[0, (1 - scale) * 1.4, 0]}>
      {(empty ? [null, null, null, null] : samples).map((s, i) => (
        <Tube
          key={s ? s.date : `ghost-${i}`}
          sample={s}
          index={i}
          x={(i - (count - 1) / 2) * SPACING}
          selected={!empty && i === selected}
          startTime={startTime}
          reduced={reduced}
          stripes={stripes}
          onSelect={onSelect}
        />
      ))}
      {/* frosted collar the tubes stand through */}
      <mesh position={[0, R + H * 0.36, 0]} geometry={collarGeo}>
        <meshPhysicalMaterial
          color="#e3f1f6"
          transparent
          opacity={0.82}
          roughness={0.32}
          clearcoat={1}
          clearcoatRoughness={0.15}
          envMapIntensity={1}
        />
      </mesh>
      {/* base */}
      <mesh position={[0, -0.06, 0]} geometry={baseGeo}>
        <meshStandardMaterial color="#47739a" roughness={0.42} metalness={0.15} />
      </mesh>
      <mesh position={[0, -0.15, 0]} rotation={[-Math.PI / 2, 0, 0]}>
        <planeGeometry args={[width + 2.2, 2.6]} />
        <meshBasicMaterial map={shadow} transparent depthWrite={false} />
      </mesh>
    </group>
  );
};

interface Props {
  snapshot: LongitudinalSnapshot | null;
}

const SampleViewer3D: React.FC<Props> = ({ snapshot }) => {
  const samples = useMemo(() => computeSamples(snapshot), [snapshot]);
  const reduced = !!useReducedMotion();
  const apiRef = useRef<ViewApi | null>(null);
  const swayStopped = useRef(false);
  const [selected, setSelected] = useState(-1);
  const fine = useMemo(() => window.matchMedia("(pointer: fine)").matches, []);

  // Default to the latest report date whenever the data changes.
  useEffect(() => {
    setSelected(samples.length - 1);
  }, [samples]);

  useEffect(() => () => void (document.body.style.cursor = ""), []);

  const onInteract = React.useCallback(() => {
    swayStopped.current = true;
  }, []);

  const sel = selected >= 0 ? samples[selected] : undefined;
  const empty = samples.length === 0;

  return (
    <div className="flex flex-col h-full">
      {/* Selected sample */}
      {sel && (
        <div className="tile px-3.5 py-2.5 self-start flex items-end gap-4" aria-live="polite">
          <div>
            <div className="text-[13px] font-medium">{prettyDate(sel.date)}</div>
            <div className="text-[12px] text-ink-2 mt-0.5">
              {sel.restatementOnly ? "Only in a later report's trend column" : sel.lab}
            </div>
          </div>
          <div className="readout text-[24px]">
            {sel.count}
            <span className="text-[12px] text-ink-2 ml-1 tracking-normal">results</span>
          </div>
        </div>
      )}
      <div className="relative flex-1 min-h-[300px] sm:min-h-[340px]">
        <Canvas
          frameloop="demand"
          dpr={[1, 2]}
          camera={{ position: [HOME.x, HOME.y, HOME.z], fov: 30, near: 0.1, far: 60 }}
          gl={{ antialias: true, alpha: true }}
          style={{ position: "absolute", inset: 0, touchAction: "pan-y" }}
          aria-hidden="true"
        >
          <LocalEnvironment />
          <ambientLight intensity={0.45} />
          <directionalLight position={[3, 6, 5]} intensity={1.5} />
          <directionalLight position={[-4, 3, -3]} intensity={0.55} color="#aed6e2" />
          <RackScene
            samples={samples}
            selected={selected}
            reduced={reduced}
            swayStopped={swayStopped}
            onSelect={setSelected}
          />
          <CameraRig apiRef={apiRef} onInteract={onInteract} />
        </Canvas>

        {/* Zoom controls */}
        <div className="absolute right-0 top-1/2 -translate-y-1/2 flex flex-col gap-2">
          <button className="btn btn-round" aria-label="Zoom in" title="Zoom in" onClick={() => apiRef.current?.zoom(1)}>
            <Plus className="w-4 h-4" />
          </button>
          <button className="btn btn-round" aria-label="Zoom out" title="Zoom out" onClick={() => apiRef.current?.zoom(-1)}>
            <Minus className="w-4 h-4" />
          </button>
          <button className="btn btn-round" aria-label="Reset view" title="Reset view" onClick={() => apiRef.current?.fit()}>
            <Maximize2 className="w-4 h-4" />
          </button>
        </div>

        {empty && (
          <p className="absolute inset-x-0 bottom-2 text-center text-[14px] text-ink-2">
            No samples yet. Load reports to fill the rack.
          </p>
        )}
        {!empty && fine && (
          <p className="absolute left-0 bottom-1 text-[12px] text-ink-2 pointer-events-none">Drag to turn the rack</p>
        )}
      </div>

      {/* Report dates: keyboard-reachable way to pick a tube */}
      {!empty && (
        <div role="group" aria-label="Report dates" className="flex flex-wrap justify-center gap-1.5 mt-3">
          {samples.map((s, i) => (
            <button
              key={s.date}
              onClick={() => setSelected(i)}
              aria-pressed={i === selected}
              className={`rounded-2xl px-3 py-1.5 text-center cursor-pointer transition-colors ${
                i === selected ? "glow-pill" : "hover:bg-white/80"
              }`}
            >
              <span className="flex items-center justify-center gap-1.5 text-[13px] font-medium">
                <span className="w-2 h-2 rounded-full" style={{ background: LIQUID[i % LIQUID.length] }} aria-hidden="true" />
                {prettyDate(s.date)}
              </span>
              <span className="block text-[11.5px] text-ink-2">
                {s.restatementOnly ? "Trend column" : `${s.count} results`}
              </span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
};

export default SampleViewer3D;
