"use client";

import { useEffect, useRef, useState } from "react";
import { Icon } from "../../../_components/Icon";
import { Modal } from "../../../_components/ui";
import { ApiError, api, newKey } from "../../../_lib/api";

type Stage = "idle" | "starting" | "recording" | "transcribing" | "review";
const RATE = 16000;
const MAX_SAMPLES = RATE * 30;

/** A small PCM WAV; recordings stay in browser memory until uploaded for transcription. */
function makeWav(chunks: Int16Array[], count: number): Blob {
  const buffer = new ArrayBuffer(44 + count * 2);
  const view = new DataView(buffer);
  const write = (offset: number, text: string) => {
    for (let i = 0; i < text.length; i++) view.setUint8(offset + i, text.charCodeAt(i));
  };
  write(0, "RIFF"); view.setUint32(4, 36 + count * 2, true); write(8, "WAVE");
  write(12, "fmt "); view.setUint32(16, 16, true); view.setUint16(20, 1, true);
  view.setUint16(22, 1, true); view.setUint32(24, RATE, true); view.setUint32(28, RATE * 2, true);
  view.setUint16(32, 2, true); view.setUint16(34, 16, true); write(36, "data"); view.setUint32(40, count * 2, true);
  let offset = 44;
  for (const chunk of chunks) for (const value of chunk) { view.setInt16(offset, value, true); offset += 2; }
  return new Blob([buffer], { type: "audio/wav" });
}

export function VoiceInput({ disabled, onAccept }: { disabled: boolean; onAccept: (text: string) => void }) {
  const [open, setOpen] = useState(false);
  const [stage, setStage] = useState<Stage>("idle");
  const [elapsed, setElapsed] = useState(0);
  const [transcript, setTranscript] = useState("");
  const [error, setError] = useState("");
  const stream = useRef<MediaStream | null>(null);
  const context = useRef<AudioContext | null>(null);
  const processor = useRef<ScriptProcessorNode | null>(null);
  const source = useRef<MediaStreamAudioSourceNode | null>(null);
  const silence = useRef<GainNode | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const request = useRef<AbortController | null>(null);
  const chunks = useRef<Int16Array[]>([]);
  const samples = useRef(0);
  const phase = useRef(0);
  const recording = useRef(false);
  const session = useRef(0);
  const finishRef = useRef<() => void>(() => undefined);

  const releaseCapture = () => {
    recording.current = false;
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    if (processor.current) { processor.current.onaudioprocess = null; processor.current.disconnect(); }
    source.current?.disconnect(); silence.current?.disconnect();
    stream.current?.getTracks().forEach((track) => track.stop());
    if (context.current && context.current.state !== "closed") void context.current.close().catch(() => undefined);
    stream.current = null; context.current = null; processor.current = null; source.current = null; silence.current = null;
  };
  const clear = () => {
    session.current += 1; request.current?.abort(); request.current = null;
    releaseCapture(); chunks.current = []; samples.current = 0; phase.current = 0;
  };
  useEffect(() => () => { clear(); }, []); // release the microphone on navigation

  const close = () => { clear(); setOpen(false); setStage("idle"); setTranscript(""); setError(""); setElapsed(0); };

  const finish = async () => {
    if (!recording.current) return;
    const current = session.current;
    const collected = chunks.current; const count = samples.current;
    releaseCapture(); chunks.current = []; samples.current = 0; phase.current = 0;
    if (!count) { setStage("idle"); setError("녹음된 소리가 없어요. 다시 시도해 주세요."); return; }
    const form = new FormData();
    form.append("audio", makeWav(collected, count), "recording.wav");
    const controller = new AbortController(); request.current = controller;
    setStage("transcribing"); setError("");
    try {
      const result = await api<{ transcript: string }>("POST", "/voice-transcriptions", { form, idempotencyKey: newKey(), signal: controller.signal });
      if (session.current !== current) return;
      setTranscript(result.transcript); setStage("review");
    } catch (e) {
      if (session.current !== current || controller.signal.aborted) return;
      setError(e instanceof ApiError ? e.message : "음성을 변환하지 못했어요. 다시 녹음하거나 글로 입력해 주세요.");
      setStage("idle");
    } finally { if (request.current === controller) request.current = null; }
  };
  finishRef.current = () => { void finish(); };

  const start = async () => {
    if (!navigator.mediaDevices?.getUserMedia) { setError("이 브라우저에서 마이크를 사용할 수 없어요. 글로 입력해 주세요."); return; }
    setStage("starting"); setError(""); setElapsed(0); setTranscript("");
    const current = ++session.current;
    let obtained: MediaStream | null = null;
    try {
      obtained = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true }, video: false });
      if (session.current !== current) { obtained.getTracks().forEach((track) => track.stop()); return; }
      stream.current = obtained;
      const AudioCtor = window.AudioContext ?? (window as typeof window & { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
      if (!AudioCtor) throw new Error("audio unavailable");
      const audio = new AudioCtor(); context.current = audio;
      const src = audio.createMediaStreamSource(obtained); source.current = src;
      const node = audio.createScriptProcessor(4096, 1, 1); processor.current = node;
      const gain = audio.createGain(); gain.gain.value = 0; silence.current = gain;
      chunks.current = []; samples.current = 0; phase.current = 0; recording.current = true;
      node.onaudioprocess = (event) => {
        if (!recording.current) return;
        const input = event.inputBuffer.getChannelData(0); const ratio = audio.sampleRate / RATE;
        let position = phase.current; const output: number[] = [];
        while (position < input.length && samples.current + output.length < MAX_SAMPLES) {
          const value = Math.max(-1, Math.min(1, input[Math.floor(position)]));
          output.push(value < 0 ? Math.round(value * 32768) : Math.round(value * 32767));
          position += ratio;
        }
        phase.current = position - input.length;
        if (output.length) { chunks.current.push(Int16Array.from(output)); samples.current += output.length; }
        setElapsed(Math.min(30, Math.floor(samples.current / RATE)));
        if (samples.current >= MAX_SAMPLES) queueMicrotask(() => finishRef.current());
      };
      src.connect(node); node.connect(gain); gain.connect(audio.destination);
      await audio.resume();
      if (session.current !== current) return;
      setStage("recording"); timer.current = setTimeout(() => finishRef.current(), 30_000);
    } catch (e) {
      if (session.current !== current) { obtained?.getTracks().forEach((track) => track.stop()); return; }
      releaseCapture(); chunks.current = [];
      const name = e instanceof DOMException ? e.name : "";
      setError(name === "NotAllowedError" || name === "SecurityError" ? "마이크 권한이 없어요. 권한을 허용하거나 글로 입력해 주세요." :
        name === "NotFoundError" ? "마이크를 찾을 수 없어요. 연결을 확인하거나 글로 입력해 주세요." : "마이크를 사용할 수 없어요. 글로 입력해 주세요.");
      setStage("idle");
    }
  };

  return <>
    <button className="icon-btn" type="button" aria-label="음성으로 입력" title="음성으로 입력" disabled={disabled} onClick={() => setOpen(true)}><Icon name="mic" /></button>
    {open && <Modal label="음성으로 입력" onClose={close}>
      <div className="stack"><h2>음성으로 입력</h2>
        <p className="small muted">최대 30초까지 녹음해요. 음성은 문자 변환을 위해 OpenAI로 전송하며 원본은 저장하지 않아요.</p>
        {(stage === "idle" || stage === "starting") && <button type="button" className="btn btn-primary" disabled={stage === "starting"} onClick={() => void start()}>{stage === "starting" ? "마이크 연결 중…" : "녹음 시작"}</button>}
        {stage === "recording" && <><p role="status">녹음 중 {elapsed} / 30초</p><button type="button" className="btn btn-primary" onClick={() => void finish()}>녹음 마치고 변환</button></>}
        {stage === "transcribing" && <p role="status">음성을 글로 바꾸고 있어요…</p>}
        {stage === "review" && <><label className="stack" style={{ gap: "var(--space-2)" }}>전사문 확인 및 수정<textarea className="input" rows={5} maxLength={2000} value={transcript} onChange={(e) => setTranscript(e.target.value)} /></label>
          <p className="help">확인한 내용을 입력창에 넣어요. 보내기 전까지 기록은 저장되지 않아요.</p>
          <button type="button" className="btn btn-primary" disabled={!transcript.trim()} onClick={() => { onAccept(transcript.trim()); close(); }}>입력창에 넣기</button></>}
        {error && <p className="help is-error" role="alert">{error}</p>}
        <button type="button" className="btn btn-ghost" onClick={close}>취소</button>
      </div>
    </Modal>}
  </>;
}
