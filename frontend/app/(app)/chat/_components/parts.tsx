"use client";

import Link from "next/link";
import { useState } from "react";
import { Icon } from "../../../_components/Icon";
import { Mascot, Polaroid } from "../../../_components/ui";
import type { Photo } from "../../../_mock/data";

export function UserMessage({ time, voice, photos, children }: { time: string; voice?: boolean; photos?: Photo[]; children?: React.ReactNode }) {
  return (
    <div className="msg msg-user">
      <span className="msg-time">{time}</span>
      <div className="stack" style={{ gap: 6, justifyItems: "end" }}>
        {voice && (
          <span className="badge">
            <Icon name="mic" size={12} /> 음성 전사문 확인 후 보냄
          </span>
        )}
        {photos && (
          <div className="msg-photos">
            {photos.map((p, i) => (
              <div key={p.id} style={{ transform: `rotate(${i % 2 ? 2 : -3}deg)` }}>
                <Polaroid photo={p} caption={null} />
              </div>
            ))}
          </div>
        )}
        {children && <div className="bubble">{children}</div>}
      </div>
    </div>
  );
}

export function AiMessage({ children }: { children: React.ReactNode }) {
  return (
    <div className="msg msg-ai">
      <Mascot size={36} />
      <div className="bubble">{children}</div>
    </div>
  );
}

export function CardStatus({ state }: { state: "saved" | "draft" | "failed" | "deleted" | "cancelled" }) {
  if (state === "saved")
    return (
      <span className="badge badge-saved">
        <Icon name="check" size={12} /> 저장됨
      </span>
    );
  if (state === "draft")
    return (
      <span className="badge badge-proposal">
        <Icon name="pencil" size={12} /> 초안
      </span>
    );
  return <span className="badge">{{ failed: "저장 실패", deleted: "삭제됨", cancelled: "저장 안 함" }[state]}</span>;
}

export type Row = [label: string, value: React.ReactNode];

export function Rows({ rows }: { rows: Row[] }) {
  return (
    <dl>
      {rows.map(([k, v]) => (
        <div key={k} style={{ display: "contents" }}>
          <dt>{k}</dt>
          <dd style={{ gridColumn: "2 / -1" }}>{v}</dd>
        </div>
      ))}
    </dl>
  );
}

/**
 * 자동 저장 결과 카드 (FR-014, FR-035). 일반 기록은 승인 버튼 없이 저장하고,
 * 저장한 뒤 상세·수정·삭제로 갈 수 있게 한다. 저장에 실패하면 다시 시도할 수 있다.
 */
export function SavedCard({
  title,
  rows,
  href,
  hrefLabel,
  note,
  deletedNote,
  startFailed,
}: {
  title: string;
  rows: Row[];
  href: string;
  hrefLabel: string;
  note?: React.ReactNode;
  deletedNote: string;
  startFailed?: boolean;
}) {
  const [state, setState] = useState<"saved" | "failed" | "deleted">(startFailed ? "failed" : "saved");
  return (
    <div className={`proposal${state === "saved" ? " is-saved" : ""}`} style={state === "saved" ? undefined : { borderStyle: "solid", borderColor: "var(--color-border)" }}>
      <div className="row between">
        <strong>{title}</strong>
        <CardStatus state={state} />
      </div>
      {state !== "deleted" && <Rows rows={rows} />}
      {state === "failed" && (
        <>
          <p className="help" role="alert">
            연결이 끊겨 저장하지 못했어요. 다시 시도해도 같은 기록이 두 번 저장되지 않아요.
          </p>
          <div>
            <button className="btn btn-primary btn-sm" type="button" onClick={() => setState("saved")}>
              다시 시도하기
            </button>
          </div>
        </>
      )}
      {state === "saved" && (
        <>
          {note && <p className="help">{note}</p>}
          <div className="row">
            <Link href={href} className="btn btn-outline btn-sm">
              {hrefLabel}
            </Link>
            <button className="btn btn-ghost btn-sm" type="button" onClick={() => setState("deleted")}>
              삭제
            </button>
          </div>
        </>
      )}
      {state === "deleted" && <p className="help">{deletedNote}</p>}
    </div>
  );
}
