"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Icon } from "../../_components/Icon";
import { usePet, usePetId } from "../../_components/MockState";
import { Mascot, Modal } from "../../_components/ui";
import { ApiError, api, del, get, newKey, patch, post } from "../../_lib/api";
import { uploadDocument } from "../../_components/DocumentReview";
import { toPhoto } from "../../_lib/photos";
import type { ChatReply, ConversationCreated, ConversationOut, ConversationSummary, MessageOut, Page, PhotoOut } from "../../_lib/types";
import type { Photo } from "../../_mock/data";
import { ChatCard } from "./_components/cards";
import { VoiceInput } from "./_components/VoiceInput";
import { removeRepeatedNotice } from "./_lib/noticeText";
import { AiMessage, UserMessage } from "./_components/parts";

const examples = [
  { icon: "📷", title: "사진 등록", text: "(사진 첨부) 공원에서 산책하다가 친구를 만났어" },
  { icon: "🐾", title: "활동 기록", text: "오늘 저녁에 40분 산책했어" },
  { icon: "⚖️", title: "건강 기록", text: "오늘 몸무게 4.2kg이고 기침을 두 번 했어" },
  { icon: "🗓️", title: "일정 등록", text: "다음 주 화요일 오후 3시에 발톱 정리 예약" },
  { icon: "📖", title: "다이어리 만들기", text: "지난주 여행 일지 만들어줘" },
  { icon: "🔎", title: "사진 찾기", text: "작년 여름 바다 사진 찾아줘" },
  { icon: "🍇", title: "위험 음식 질문", text: "강아지가 포도 먹어도 돼?" },
];
const memorialTitles = ["다이어리 만들기", "사진 찾기"];


const kstTime = (iso: string) =>
  new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", hour: "numeric", minute: "2-digit", hour12: true }).format(new Date(iso));
const kstDay = (iso: string) => new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Seoul" }).format(new Date(iso));

/** Sidebar grouping by last message day (오늘 / 이번 주 / 이전). */
function groupOf(iso: string) {
  const days = (Date.now() - new Date(kstDay(iso)).getTime()) / 86_400_000;
  return days < 1 ? "오늘" : days < 7 ? "이번 주" : "이전";
}

type Sending = { text: string; files: File[]; doc: File | null; source: "text" | "voice"; key: string };

export default function ChatPage() {
  const pet = usePet();
  const petId = usePetId();
  const [sessions, setSessions] = useState<ConversationSummary[]>([]);
  const [active, setActive] = useState<string>("new");
  const [conv, setConv] = useState<ConversationOut | null>(null);
  const [messages, setMessages] = useState<MessageOut[]>([]);
  const [photoMap, setPhotoMap] = useState<Record<string, Photo>>({});
  const [input, setInput] = useState("");
  const [inputSource, setInputSource] = useState<"text" | "voice">("text");
  const [files, setFiles] = useState<File[]>([]);
  const [doc, setDoc] = useState<File | null>(null);
  const [sending, setSending] = useState(false);
  const [pending, setPending] = useState<Sending | null>(null);
  const [error, setError] = useState("");
  const [showSessions, setShowSessions] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [renaming, setRenaming] = useState<{ id: string; title: string } | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const docRef = useRef<HTMLInputElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const retry = useRef<Sending | null>(null);

  const isNew = active === "new";
  const groups = Array.from(new Set(sessions.map((s) => groupOf(s.last_message_at))));
  const deleting = sessions.find((s) => s.id === deletingId);
  const shown = pet.status === "living" ? examples : examples.filter((e) => memorialTitles.includes(e.title));

  const loadSessions = useCallback(async () => {
    const page = await get<Page<ConversationSummary>>("/conversations", { limit: 50 });
    setSessions(page.items);
  }, []);

  /** Fetches photos that messages or cards refer to and are not loaded yet. */
  const loadPhotos = useCallback(
    async (ids: string[]) => {
      const missing = ids.filter((id) => !photoMap[id]);
      if (missing.length === 0) return;
      const got = await Promise.all(missing.map((id) => get<PhotoOut>(`/pets/${petId}/photos/${id}`).catch(() => null)));
      setPhotoMap((m) => {
        const next = { ...m };
        got.forEach((p) => p && (next[p.id] = toPhoto(p)));
        return next;
      });
    },
    [petId, photoMap],
  );

  const photoIdsOf = (ms: MessageOut[]) => ms.flatMap((m) => [...(m.photo_ids ?? []), ...m.cards.flatMap((c) => (c.refs ?? []).filter((r) => r.type === "photo").map((r) => r.id))]);

  useEffect(() => {
    loadSessions().catch(() => setError("대화 목록을 불러오지 못했어요."));
  }, [loadSessions]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight });
  }, [messages, sending]);

  const openSession = async (id: string) => {
    setShowSessions(false);
    setInput("");
    setInputSource("text");
    setFiles([]);
    setError("");
    retry.current = null;
    if (id === "new") {
      setActive("new");
      setConv(null);
      setMessages([]);
      return;
    }
    try {
      const [c, page] = await Promise.all([get<ConversationOut>(`/conversations/${id}`), get<Page<MessageOut>>(`/conversations/${id}/messages`, { limit: 100 })]);
      const ordered = [...page.items].reverse();
      setActive(id);
      setConv(c);
      setMessages(ordered);
      void loadPhotos(photoIdsOf(ordered));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "대화를 열지 못했어요.");
    }
  };

  const apply = (reply: ChatReply) => {
    setConv(reply.conversation);
    setActive(reply.conversation.id);
    setMessages((xs) => [...xs, reply.user_message, reply.assistant_message]);
    void loadPhotos(photoIdsOf([reply.user_message, reply.assistant_message]));
    void loadSessions();
  };

  /** Uploads attached photos, then sends the message. A failed attempt is retried with the same keys. */
  const send = async (attempt: Sending) => {
    setSending(true);
    setError("");
    retry.current = attempt;
    setPending(attempt);
    setInput("");
    setInputSource("text");
    setFiles([]);
    setDoc(null);
    try {
      let convId = conv?.id;
      if (!convId) {
        const c = await post<ConversationCreated>("/conversations");
        convId = c.id;
      }
      let photoIds: string[] = [];
      if (attempt.files.length > 0) {
        const form = new FormData();
        attempt.files.forEach((f) => form.append("files", f));
        const up = await api<{ items: PhotoOut[] }>("POST", `/pets/${petId}/photos`, { form, idempotencyKey: `${attempt.key}-photos` });
        photoIds = up.items.map((p) => p.id);
        setPhotoMap((m) => {
          const next = { ...m };
          up.items.forEach((p) => (next[p.id] = toPhoto(p)));
          return next;
        });
      }
      let docId: string | undefined;
      if (attempt.doc) docId = (await uploadDocument(petId, attempt.doc, `${attempt.key}-doc`)).id;
      const reply = await post<ChatReply>(
        `/conversations/${convId}/messages`,
        { content: attempt.text, input_source: attempt.source, photo_ids: photoIds, temp_document_id: docId },
        `${attempt.key}-message`,
      );
      apply(reply);
      retry.current = null;
    } catch (e) {
      setInput(attempt.text);
      setInputSource(attempt.source);
      setFiles(attempt.files);
      setDoc(attempt.doc);
      setError(e instanceof ApiError ? e.message : "보내지 못했어요. 다시 보내도 같은 기록이 두 번 저장되지 않아요.");
    } finally {
      setPending(null);
      setSending(false);
    }
  };

  const submit = () => {
    const text = input.trim();
    if ((!text && files.length === 0 && !doc) || sending) return;
    if (text.length > 2000) { setError("메시지는 2,000자 이하로 줄여 주세요."); return; }
    const same =
      retry.current &&
      retry.current.text === text &&
      retry.current.source === inputSource &&
      retry.current.files.length === files.length &&
      retry.current.files.every((file, index) => file === files[index]) &&
      retry.current.doc === doc;
    void send(same && retry.current ? retry.current : { text, files, doc, source: inputSource, key: newKey() });
  };

  const answer = async (actionId: string) => {
    if (!conv) return;
    const reply = await post<ChatReply>(`/conversations/${conv.id}/actions`, { action_id: actionId }, newKey());
    apply(reply);
  };

  const lastAssistant = [...messages].reverse().find((m) => m.role === "assistant");
  const awaiting = conv?.state === "awaiting_clarification";
  const title = isNew ? "새 대화" : (sessions.find((s) => s.id === active)?.title ?? conv?.title ?? "대화");

  return (
    <div className="chat-layout">
      {/* 과거 대화 목록 (FR-016, FR-017) */}
      <aside className={`card chat-sessions${showSessions ? " is-open" : ""}`} aria-label="대화 목록">
        <button className="btn btn-primary btn-block" type="button" onClick={() => void openSession("new")}>
          <Icon name="plus" /> 새 대화
        </button>
        <div className="list">
          {groups.map((g) => (
            <div key={g}>
              <div className="session-group">{g}</div>
              {sessions
                .filter((s) => groupOf(s.last_message_at) === g)
                .map((s) => (
                  <div key={s.id} className="row" style={{ flexWrap: "nowrap", gap: 0 }}>
                    <button type="button" style={{ minWidth: 0, flex: "1 1 0", width: "auto" }} className={`session-item${active === s.id ? " is-active" : ""}`} onClick={() => void openSession(s.id)}>
                      <span className="grow ellipsis">{s.title}</span>
                      <span className="tiny num">
                        {Number(kstDay(s.last_message_at).slice(5, 7))}.{Number(kstDay(s.last_message_at).slice(8))}
                      </span>
                    </button>
                    <button type="button" className="icon-btn" style={{ flex: "none" }} aria-label={`${s.title} 이름 바꾸기`} onClick={() => setRenaming({ id: s.id, title: s.title })}>
                      <Icon name="pencil" size={16} />
                    </button>
                    <button type="button" className="icon-btn" style={{ flex: "none" }} aria-label={`${s.title} 대화 삭제`} onClick={() => setDeletingId(s.id)}>
                      <Icon name="trash" size={16} />
                    </button>
                  </div>
                ))}
            </div>
          ))}
        </div>
      </aside>

      <section className="card chat-main">
        <div className="row" style={{ padding: "var(--space-2) var(--space-4)", minHeight: 56, borderBottom: "1px solid var(--color-border)", flexWrap: "nowrap" }}>
          <button className="icon-btn chat-mobile-bar" type="button" aria-label="대화 목록" aria-expanded={showSessions} onClick={() => setShowSessions((v) => !v)}>
            <Icon name="chat" />
          </button>
          <h1 className="ellipsis" style={{ font: "var(--text-h3)" }}>
            {title}
          </h1>
        </div>

        <div className="chat-scroll" ref={scrollRef}>
          <div className="chat-inner" key={active}>
            {messages.length > 0 || pending ? (
              <>
                {messages.map((m) => (
                  <MessageView key={m.id} m={m} petId={petId} photoMap={photoMap} onAction={answer} lastId={lastAssistant?.id} awaiting={awaiting} />
                ))}
                {pending && (
                  <UserMessage time={kstTime(new Date().toISOString())} voice={pending.source === "voice"}>
                    {pending.files.length > 0 && (
                      <span className="row" style={{ gap: 4, marginBottom: 6 }}>
                        {pending.files.map((f, i) => (
                          <FilePreview key={i} file={f} size={72} />
                        ))}
                      </span>
                    )}
                    {pending.doc && (
                      <span className="row small" style={{ gap: 4, marginBottom: 6 }}>
                        <Icon name="file" size={16} /> 진료 문서 1장
                      </span>
                    )}
                    {pending.text}
                  </UserMessage>
                )}
                {sending && (
                  <AiMessage>
                    <span className="typing" aria-label="답을 만드는 중">
                      <i />
                      <i />
                      <i />
                    </span>
                  </AiMessage>
                )}
              </>
            ) : (
              <div className="chat-welcome">
                <Mascot size={64} />
                <h2>무엇을 도와드릴까요?</h2>
                <p className="muted small">
                  사진과 활동, 건강, 일정은 알려주시면 바로 저장해요.
                  <br />
                  진단서 내용과 다이어리는 확인을 받은 뒤에 저장해요.
                </p>
                <div className="suggest-grid">
                  {shown.map((s) => (
                    <button key={s.title} type="button" className="suggest-card" onClick={() => { setInput(s.text); setInputSource("text"); }}>
                      <b>
                        <span aria-hidden="true">{s.icon}</span>
                        {s.title}
                      </b>
                      <span className="muted">{s.text}</span>
                    </button>
                  ))}
                </div>
                <p className="help">위험 음식은 답해 드리지만, 질병 진단이나 치료 상담은 하지 않아요.</p>
              </div>
            )}
          </div>
        </div>

        {/* 사진, 진료 문서, 확인한 음성 전사문을 함께 보낼 수 있다. */}
        <div className="composer">
          <form
            className="composer-inner"
            onSubmit={(e) => {
              e.preventDefault();
              submit();
            }}
          >
            {doc && (
              <div className="row small">
                <Icon name="file" size={16} /> 진료 문서 1장: {doc.name}
                <button type="button" className="icon-btn" aria-label="진료 문서 빼기" onClick={() => setDoc(null)}>
                  <Icon name="x" size={14} />
                </button>
              </div>
            )}
            {files.length > 0 && (
              <div className="stack" style={{ gap: "var(--space-1)" }}>
                <p className="small muted" role="status">사진 {files.length}장 첨부됨</p>
                <div
                  className="row"
                  role="list"
                  aria-label="첨부한 사진"
                  style={{ gap: "var(--space-3)", flexWrap: "nowrap", overflowX: "auto", padding: "var(--space-2)" }}
                >
                  {files.map((f, i) => (
                    <div key={`${f.name}-${f.lastModified}-${i}`} role="listitem" style={{ width: 120, flex: "0 0 120px", minWidth: 0 }}>
                      <div style={{ position: "relative", width: 64, height: 64 }}>
                        <FilePreview file={f} />
                        <button
                          type="button"
                          className="icon-btn"
                          aria-label={`${f.name} 빼기`}
                          style={{ position: "absolute", top: -8, right: -8, width: 24, height: 24, minHeight: 24, background: "var(--color-surface)", borderRadius: "50%" }}
                          onClick={() => setFiles((xs) => xs.filter((_, j) => j !== i))}
                        >
                          <Icon name="x" size={14} />
                        </button>
                      </div>
                      <span className="tiny muted ellipsis" style={{ display: "block", marginTop: "var(--space-1)" }} title={f.name}>{f.name}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
            <div className="composer-box">
              <input
                ref={fileRef}
                type="file"
                accept="image/jpeg,image/png,image/webp"
                multiple
                hidden
                onChange={(e) => {
                  const selected = Array.from(e.currentTarget.files ?? []);
                  setFiles((xs) => [...xs, ...selected].slice(0, 10));
                  e.currentTarget.value = "";
                }}
              />
              <button className="icon-btn" type="button" aria-label="사진 첨부" title="사진 첨부" onClick={() => fileRef.current?.click()}>
                <Icon name="camera" />
              </button>
              <input
                ref={docRef}
                type="file"
                accept="image/jpeg,image/png,image/webp"
                hidden
                onChange={(e) => {
                  setDoc(e.target.files?.[0] ?? null);
                  e.target.value = "";
                }}
              />
              <button className="icon-btn" type="button" aria-label="진료 문서 첨부" title="진단서·검사결과지·처방전 사진 첨부" onClick={() => docRef.current?.click()}>
                <Icon name="file" />
              </button>
              <label className="sr-only" htmlFor="chat-input">
                메시지 입력
              </label>
              <textarea
                id="chat-input"
                rows={1}
                placeholder="메시지 입력"
                value={input}
                onChange={(e) => { setInput(e.target.value); if (!e.target.value) setInputSource("text"); }}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                    e.preventDefault();
                    submit();
                  }
                }}
              />
              <VoiceInput key={active} disabled={sending} onAccept={(text) => {
                setInput((previous) => previous.trim() ? `${previous.trim()}\n${text}` : text);
                setInputSource("voice");
              }} />
              <button className="send-btn" type="submit" aria-label="보내기" disabled={sending || (!input.trim() && files.length === 0 && !doc)}>
                <Icon name="send" />
              </button>
            </div>
            {error && (
              <p className="help is-error" role="alert">
                {error}
              </p>
            )}
            <p className="help">진단서 원본은 읽은 뒤 바로 폐기해요.{inputSource === "voice" && " 음성 전사문을 확인한 뒤 보내 주세요."}</p>
          </form>
        </div>
      </section>

      {deleting && (
        <Modal label="대화 삭제" alert onClose={() => setDeletingId(null)}>
          <h2>대화를 삭제할까요?</h2>
          <p className="muted">“{deleting.title}” 대화만 삭제돼요. 저장한 사진·활동·일정·건강 기록·다이어리는 그대로 남아요.</p>
          <div className="row" style={{ justifyContent: "flex-end" }}>
            <button className="btn btn-ghost" type="button" onClick={() => setDeletingId(null)}>
              취소
            </button>
            <button
              className="btn btn-danger is-filled"
              type="button"
              onClick={() => {
                void del(`/conversations/${deleting.id}`).then(
                  () => {
                    setSessions((xs) => xs.filter((x) => x.id !== deleting.id));
                    if (active === deleting.id) void openSession("new");
                    setDeletingId(null);
                  },
                  (e) => {
                    setError(e instanceof ApiError ? e.message : "삭제하지 못했어요.");
                    setDeletingId(null);
                  },
                );
              }}
            >
              삭제하기
            </button>
          </div>
        </Modal>
      )}

      {renaming && (
        <Modal label="대화 이름 바꾸기" onClose={() => setRenaming(null)}>
          <h2>대화 이름 바꾸기</h2>
          <form
            className="stack"
            onSubmit={(e) => {
              e.preventDefault();
              const next = renaming.title.trim();
              if (!next) return;
              void patch<ConversationOut>(`/conversations/${renaming.id}`, { title: next }).then(
                (c) => {
                  setSessions((xs) => xs.map((x) => (x.id === c.id ? { ...x, title: c.title } : x)));
                  setRenaming(null);
                },
                (err) => {
                  setError(err instanceof ApiError ? err.message : "이름을 바꾸지 못했어요.");
                  setRenaming(null);
                },
              );
            }}
          >
            <div className="field">
              <label htmlFor="rename-title">새 이름 (1~60자)</label>
              <input id="rename-title" className="input" required maxLength={60} value={renaming.title} onChange={(e) => setRenaming({ ...renaming, title: e.target.value })} />
            </div>
            <div className="row" style={{ justifyContent: "flex-end" }}>
              <button className="btn btn-ghost" type="button" onClick={() => setRenaming(null)}>
                취소
              </button>
              <button className="btn btn-primary" type="submit">
                바꾸기
              </button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  );
}

/** Thumbnail of a file chosen for upload (object URL is released on unmount). */
function FilePreview({ file, size = 64 }: { file: File; size?: number }) {
  const [url, setUrl] = useState("");
  useEffect(() => {
    const u = URL.createObjectURL(file);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [file]);
  return url ? (
    // eslint-disable-next-line @next/next/no-img-element -- local blob preview
    <img src={url} alt={file.name} style={{ width: size, height: size, objectFit: "cover", borderRadius: "var(--radius-sm)", display: "block" }} />
  ) : (
    <span style={{ width: size, height: size, display: "block" }} />
  );
}

function MessageView({
  m,
  petId,
  photoMap,
  onAction,
  lastId,
  awaiting,
}: {
  m: MessageOut;
  petId: string;
  photoMap: Record<string, Photo>;
  onAction: (id: string) => Promise<void>;
  lastId?: string;
  awaiting: boolean;
}) {
  if (m.role === "user") {
    const ps = (m.photo_ids ?? []).map((id) => photoMap[id]).filter(Boolean);
    return (
      <UserMessage time={kstTime(m.created_at)} voice={m.input_source === "voice"} photos={ps.length ? ps : undefined}>
        {m.content || (ps.length ? undefined : "진료 문서 1장")}
      </UserMessage>
    );
  }
  const content = removeRepeatedNotice(m.content, m.cards);
  return (
    <>
      {content && <AiMessage>{content}</AiMessage>}
      {m.cards.map((c, i) => (
        <ChatCard key={i} card={c} petId={petId} photos={photoMap} active={awaiting && m.id === lastId && c.kind === "question"} onAction={onAction} />
      ))}
    </>
  );
}
