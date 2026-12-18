"use client";

import { useState } from "react";
import { Icon } from "../../../_components/Icon";
import { CatChip, Modal, Polaroid, Tag } from "../../../_components/ui";
import { ApiError, del, get, patch, post, put } from "../../../_lib/api";
import { toPhoto } from "../../../_lib/photos";
import type { ActivityOut, Page, PhotoOut, ShareLinkOut } from "../../../_lib/types";
import { categories, fmtDate, shortDate, type Photo } from "../../../_mock/data";

type View = "detail" | "edit" | "date" | "link" | "delete" | "share";

/** 사진 상세: 조회, 설명·태그·날짜 수정, 활동 연결, 삭제 (FR-023, FR-025~FR-030) */
export function PhotoDetail({
  photo,
  petId,
  onClose,
  onChanged,
  onDeleted,
  initialView = "detail",
}: {
  photo: Photo;
  petId: string;
  onClose: () => void;
  onChanged: (next: Photo) => void;
  onDeleted: () => void;
  initialView?: "detail" | "edit";
}) {
  const [view, setView] = useState<View>(initialView);
  const [comment, setComment] = useState(photo.comment);
  const [tags, setTags] = useState(photo.tags.join(", "));
  const [date, setDate] = useState(photo.date);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [choices, setChoices] = useState<ActivityOut[] | null>(null);
  const [shareUrl, setShareUrl] = useState("");
  const [includeComment, setIncludeComment] = useState(Boolean(photo.comment));
  const activity = photo.activity ?? null;
  const bare = !photo.comment && photo.tags.length === 0;
  const base = `/pets/${petId}/photos/${photo.id}`;

  /** Runs an API call; shows the backend's Korean message on failure. */
  const run = async (job: () => Promise<void>) => {
    setBusy(true);
    setError("");
    try {
      await job();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "요청을 처리하지 못했어요.");
    } finally {
      setBusy(false);
    }
  };

  const save = (text: string, updateActivity: boolean) =>
    run(async () => {
      const next = await patch<PhotoOut>(base, {
        comment: comment.trim(),
        tags: tags
          .split(",")
          .map((t) => t.trim().replace(/^#/, ""))
          .filter(Boolean),
        activity_date: date,
        update_linked_activity: updateActivity,
      });
      onChanged(toPhoto(next));
      setMessage(text);
      setView("detail");
    });

  const openLink = () =>
    run(async () => {
      const page = await get<Page<ActivityOut>>(`/pets/${petId}/activities`, { limit: 20 });
      setChoices(page.items);
      setView("link");
    });

  const link = (a: ActivityOut) =>
    run(async () => {
      onChanged(toPhoto(await put<PhotoOut>(`${base}/activity`, { activity_id: a.id })));
      setMessage(`${a.title}에 연결했어요. 활동 횟수는 늘어나지 않아요.`);
      setView("detail");
    });

  const unlink = () =>
    run(async () => {
      onChanged(toPhoto(await del<PhotoOut>(`${base}/activity`)));
      setMessage("활동과의 연결만 풀었어요. 활동 기록은 그대로 남아요.");
    });

  const remove = () =>
    run(async () => {
      await del(base);
      onDeleted();
    });

  const share = () => {
    setShareUrl("");
    setIncludeComment(Boolean(photo.comment));
    setError("");
    setView("share");
  };

  const createShare = () =>
    run(async () => {
      const out = await post<ShareLinkOut>(`${base}/share-links`, {
        shared_fields: includeComment && photo.comment ? ["comment"] : [],
        expires_in_days: 7,
      });
      setShareUrl(out.url ?? "");
    });

  const cancelEdit = () => {
    setComment(photo.comment);
    setTags(photo.tags.join(", "));
    setDate(photo.date);
    setView("detail");
  };

  return (
    <Modal label="사진 상세" wide onClose={onClose}>
      <div className="grid-2" style={{ alignItems: "start" }}>
        <div className="has-tape" style={{ padding: "var(--space-2)" }}>
          <Polaroid photo={photo} ratio="4 / 5" tape caption={photo.comment || shortDate(photo.date)} />
        </div>
        <div className="stack">
          <div className="row between">
            <h2>{view === "edit" || view === "date" ? "사진 정보 수정" : "사진 상세"}</h2>
            <button className="icon-btn" type="button" aria-label="닫기" onClick={onClose}>
              <Icon name="x" />
            </button>
          </div>

          {message && view === "detail" && (
            <div className="notice" role="status">
              <Icon name="check" />
              <span>{message}</span>
            </div>
          )}

          {error && (
            <div className="notice is-danger" role="alert">
              <Icon name="alert" />
              <span>{error}</span>
            </div>
          )}

          {view === "share" ? (
            <div className="stack" style={{ gap: "var(--space-2)" }}>
              {shareUrl ? <>
                <strong>공유 링크를 만들었어요</strong>
                <input className="input" readOnly value={shareUrl} aria-label="공유 링크" onFocus={(e) => e.currentTarget.select()} />
                <span className="help">링크는 7일 동안 열려요. 사진과 선택한 한 줄 설명만 보여요. 날짜·태그·활동·건강 정보는 공유하지 않아요.</span>
                <div className="row">
                  <button className="btn btn-outline btn-sm" type="button" onClick={() => void navigator.clipboard?.writeText(shareUrl)}>복사</button>
                  <button className="btn btn-ghost btn-sm" type="button" onClick={() => setView("detail")}>닫기</button>
                </div>
              </> : <>
                <strong>보낼 내용 고르기</strong>
                <label className="row small"><input type="checkbox" checked disabled /> 사진</label>
                {photo.comment && <label className="row small"><input type="checkbox" checked={includeComment} onChange={(e) => setIncludeComment(e.target.checked)} /> 한 줄 설명</label>}
                <div className="card stack" style={{ background: "var(--color-surface-muted)" }}>
                  <strong>받는 사람에게 보이는 모습</strong>
                  <Polaroid photo={photo} ratio="4 / 5" caption={includeComment ? photo.comment : ""} />
                </div>
                <p className="help">로그인 없이 7일 동안 볼 수 있어요. 날짜·태그·연결한 활동·건강 기록은 공개하지 않아요.</p>
                <div className="row">
                  <button className="btn btn-primary btn-sm" type="button" disabled={busy} onClick={createShare}>7일 공유 링크 만들기</button>
                  <button className="btn btn-ghost btn-sm" type="button" onClick={() => setView("detail")}>취소</button>
                </div>
              </>}
            </div>
          ) : view === "edit" ? (
            <form
              className="stack"
              onSubmit={(e) => {
                e.preventDefault();
                if (date !== photo.date && activity) setView("date");
                else void save("수정했어요.", false);
              }}
            >
              <div className="field">
                <label htmlFor="photo-comment">한 줄 설명 (선택)</label>
                <input id="photo-comment" className="input" value={comment} onChange={(e) => setComment(e.target.value)} placeholder="어디서 무엇을 했나요?" />
              </div>
              <div className="field">
                <label htmlFor="photo-tags">태그 (선택, 쉼표로 구분)</label>
                <input id="photo-tags" className="input" value={tags} onChange={(e) => setTags(e.target.value)} placeholder="공원, 낮잠" />
                <span className="help">태그를 바꿔도 활동 횟수는 바뀌지 않아요.</span>
              </div>
              <div className="field">
                <label htmlFor="photo-date">활동일</label>
                <input id="photo-date" className="input" type="date" required value={date} onChange={(e) => setDate(e.target.value)} />
              </div>
              <div className="row">
                <button className="btn btn-primary" type="submit" disabled={busy}>
                  저장하기
                </button>
                <button className="btn btn-ghost" type="button" onClick={cancelEdit}>
                  취소
                </button>
              </div>
            </form>
          ) : view === "date" && activity ? (
            <div className="notice is-warm">
              <Icon name="info" />
              <div className="stack" style={{ gap: "var(--space-2)" }}>
                <span>
                  사진 날짜를 <b>{fmtDate(date)}</b>로 바꿔요. 연결된 <b>{activity.title}</b> 활동의 날짜도 함께 바꿀까요? 함께 바꾸면 캘린더와 통계에도 반영돼요.
                </span>
                <div className="row">
                  <button className="btn btn-primary btn-sm" type="button" disabled={busy} onClick={() => void save("사진과 활동 날짜를 함께 바꿨어요. 캘린더와 통계에도 반영돼요.", true)}>
                    활동 날짜도 변경
                  </button>
                  <button className="btn btn-outline btn-sm" type="button" disabled={busy} onClick={() => void save("사진 날짜만 바꿨어요. 활동 날짜는 그대로예요.", false)}>
                    사진만 변경
                  </button>
                  <button className="btn btn-ghost btn-sm" type="button" onClick={() => setView("edit")}>
                    이전
                  </button>
                </div>
              </div>
            </div>
          ) : view === "link" ? (
            <div className="stack" style={{ gap: "var(--space-2)" }}>
              <strong>연결할 활동을 골라주세요</strong>
              <ul className="list" style={{ maxHeight: 260, overflowY: "auto" }}>
                {(choices ?? []).map((a) => (
                  <li key={a.id} className="list-row">
                    <CatChip cat={a.type} />
                    <span className="grow ellipsis small">
                      {shortDate(a.occurred_on)} {a.title}
                    </span>
                    <button className="btn btn-outline btn-sm" type="button" disabled={busy} onClick={() => void link(a)}>
                      연결
                    </button>
                  </li>
                ))}
                {choices && choices.length === 0 && <li className="help">연결할 수 있는 활동이 아직 없어요.</li>}
              </ul>
              <button className="btn btn-ghost btn-sm" type="button" style={{ justifySelf: "start" }} onClick={() => setView("detail")}>
                취소
              </button>
            </div>
          ) : (
            <>
              {bare ? (
                <div className="notice">
                  <Icon name="info" />
                  <span>설명 없이 올린 사진이에요. 장소나 한 일을 적어두면 나중에 찾기 쉬워요. 적지 않아도 괜찮아요.</span>
                </div>
              ) : (
                <div className="row">
                  {photo.tags.map((t) => (
                    <Tag key={t}>{t}</Tag>
                  ))}
                </div>
              )}
              <div className="card stack" style={{ background: "var(--color-surface-muted)", gap: "var(--space-2)" }}>
                <div className="row between small">
                  <span className="muted">활동일</span>
                  <span className="row" style={{ gap: 6 }}>
                    {fmtDate(photo.date, true)}
                    <span className="badge">{photo.dateSource === "posting_default" ? "게시일 기본값" : "직접 지정"}</span>
                  </span>
                </div>
                <div className="row between small">
                  <span className="muted">촬영일 (사진 정보, 참고값)</span>
                  <span>{photo.takenAt ? fmtDate(photo.takenAt, true) : <span className="muted">확인 안 됨</span>}</span>
                </div>
                <div className="row between small">
                  <span className="muted">게시일</span>
                  <span>{fmtDate(photo.postedAt, true)}</span>
                </div>
                <div className="row between small">
                  <span className="muted">연결된 활동</span>
                  {activity ? (
                    <span className="row" style={{ gap: 4 }}>
                      <CatChip cat={activity.type} label={activity.title} />
                      <button className="btn btn-ghost btn-sm" type="button" disabled={busy} onClick={() => void unlink()}>
                        연결 해제
                      </button>
                    </span>
                  ) : (
                    <button className="btn btn-ghost btn-sm" type="button" disabled={busy} onClick={() => void openLink()}>
                      <Icon name="link" size={14} /> 기존 활동에 연결
                    </button>
                  )}
                </div>
              </div>

              {view === "delete" ? (
                <div className="notice">
                  <Icon name="info" />
                  <div className="stack" style={{ gap: "var(--space-2)" }}>
                    <span>
                      사진첩에서 이 사진을 삭제할까요?
                      {activity && ` 연결된 ${categories[activity.type].label} 활동 기록은 남고 사진 연결만 해제돼요.`} 저장한 다이어리 속 사진 사본은 그대로
                      남아요.
                    </span>
                    <div className="row">
                      <button className="btn btn-danger is-filled btn-sm" type="button" disabled={busy} onClick={() => void remove()}>
                        삭제하기
                      </button>
                      <button className="btn btn-ghost btn-sm" type="button" onClick={() => setView("detail")}>
                        취소
                      </button>
                    </div>
                  </div>
                </div>
              ) : (
                <div className="row">
                  <button className="btn btn-secondary" type="button" onClick={() => setView("edit")}>
                    <Icon name="pencil" size={18} /> {bare ? "설명·태그 추가" : "수정하기"}
                  </button>
                  <button className="btn btn-outline" type="button" disabled={busy} onClick={share}>
                    <Icon name="link" size={18} /> 공유 링크
                  </button>
                  <button className="btn btn-danger" type="button" onClick={() => setView("delete")}>
                    <Icon name="trash" size={18} /> 삭제
                  </button>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </Modal>
  );
}
