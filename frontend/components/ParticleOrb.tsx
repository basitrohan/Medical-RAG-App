"use client";
import { useEffect, useRef } from "react";
import * as THREE from "three";

// Quiet ambient sphere behind the empty state. Static when reduced-motion is on.
export default function ParticleOrb() {
  const host = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = host.current!;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true });
    renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    el.appendChild(renderer.domElement);
    const scene = new THREE.Scene();
    const cam = new THREE.PerspectiveCamera(45, 1, 0.1, 50);
    cam.position.z = 6;
    const N = 1400, pos = new Float32Array(N * 3);
    for (let i = 0; i < N; i++) { // fibonacci sphere
      const y = 1 - (i / (N - 1)) * 2, r = Math.sqrt(1 - y * y), t = i * 2.399963;
      pos.set([Math.cos(t) * r * 2, y * 2, Math.sin(t) * r * 2], i * 3);
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    const mat = new THREE.PointsMaterial({ color: 0x56b9a6, size: 0.022, transparent: true, opacity: 0.55, depthWrite: false });
    const pts = new THREE.Points(geo, mat);
    scene.add(pts);
    const size = () => { const { clientWidth: w, clientHeight: h } = el; renderer.setSize(w, h); cam.aspect = w / h; cam.updateProjectionMatrix(); };
    size(); addEventListener("resize", size);
    let mx = 0, my = 0, raf = 0;
    const move = (e: PointerEvent) => { mx = (e.clientX / innerWidth - 0.5) * 0.4; my = (e.clientY / innerHeight - 0.5) * 0.4; };
    addEventListener("pointermove", move);
    const tick = () => {
      pts.rotation.y += 0.0015; pts.rotation.x += (my - pts.rotation.x) * 0.03; pts.position.x += (mx - pts.position.x) * 0.03;
      renderer.render(scene, cam); raf = requestAnimationFrame(tick);
    };
    reduce ? renderer.render(scene, cam) : tick();
    return () => { cancelAnimationFrame(raf); removeEventListener("resize", size); removeEventListener("pointermove", move); geo.dispose(); mat.dispose(); renderer.dispose(); renderer.domElement.remove(); };
  }, []);
  return <div ref={host} className="pointer-events-none absolute inset-0" aria-hidden />;
}
