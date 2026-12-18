"use client";

import Link from "next/link";
import { useState } from "react";
import { Icon } from "../../../_components/Icon";
import { CatChip, Polaroid, Tag } from "../../../_components/ui";
import { calendarHref, photoById, photoHref, photos, schedules } from "../../../_mock/data";
import { matchPhoto, parseQuery } from "../../../_mock/photoSearch";
import { AiMessage, CardStatus, Rows, SavedCard, UserMessage } from "./parts";

const schedule = (id: string) => schedules.find((s) => s.id === id)!;

/** 사진+글, 사진만, 건강 사실, 모호한 수치 (FR-014, FR-019, FR-022, FR-024, FR-036) */
function RecordSession() {
  const [weight, setWeight] = useState<"ask" | "saved" | "skipped">("ask");
  return (
    <>
      <UserMessage time="오후 6:12" photos={[photoById("p1"), { ...photoById("p1"), id: "p1b", hue: 215, scene: "⛄" }]}>
        첫눈 오는 날 산책! 코에 눈 묻힘 ㅋㅋ 50분 정도 걸었어
      </UserMessage>
      <AiMessage>사진 2장과 산책 1건을 저장했어요.</AiMessage>
      <SavedCard
        title="사진 2장 · 산책 1건"
        rows={[
          ["활동", <CatChip key="c" cat="walk" label="첫눈 산책 50분" />],
          [
            "활동일",
            <span key="d" className="row" style={{ gap: 6 }}>
              12월 9일 (수) <span className="badge">게시일 기본값</span>
            </span>,
          ],
          ["시간대", "미입력"],
          ["촬영일", "12월 9일 (사진 정보, 참고값)"],
          [
            "태그",
            <span key="t" className="row">
              <Tag>첫눈</Tag>
              <Tag>눈</Tag>
            </span>,
          ],
        ]}
        href={photoHref("p1")}
        hrefLabel="사진 보기·수정"
        note="날짜를 말하지 않아 올린 날을 활동일로 적었어요. 태그는 적어주신 글에서 뽑았어요."
        deletedNote="사진과 산책 기록을 삭제했어요."
      />

      <UserMessage time="오후 6:13" photos={[photoById("p3")]} />
      <AiMessage>사진만 저장했어요. 장소나 한 일을 적어두면 나중에 찾기 쉬워요. 적지 않아도 괜찮아요.</AiMessage>
      <SavedCard
        title="사진 1장"
        rows={[
          ["설명", <span key="n" className="muted">없음</span>],
          ["활동", <span key="a" className="muted">만들지 않음</span>],
        ]}
        href={photoHref("p3")}
        hrefLabel="설명·태그 추가"
        deletedNote="사진을 삭제했어요."
      />

      <UserMessage time="오후 6:15" voice>
        산책 다녀와서 기침을 두 번 했어. 몸무게는 4.2킬로였어
      </UserMessage>
      <AiMessage>건강 메모와 몸무게를 저장했어요.</AiMessage>
      <SavedCard
        title="건강 메모 1건 · 몸무게 1건"
        rows={[
          ["증상", "산책 다녀와서 기침을 두 번 했어요."],
          ["몸무게", "4.2kg"],
          [
            "날짜",
            <span key="d" className="row" style={{ gap: 6 }}>
              12월 9일 (수) <span className="badge">게시일 기본값</span>
            </span>,
          ],
        ]}
        href="/health"
        hrefLabel="건강관리에서 보기·수정"
        deletedNote="건강 메모와 몸무게를 삭제했어요."
      />

      <UserMessage time="오후 6:17">초코 4.5</UserMessage>
      <AiMessage>
        4.5가 무엇인지 확실하지 않아 아직 저장하지 않았어요. 몸무게 4.5kg이 맞나요?
        {weight === "ask" && (
          <span className="row" style={{ marginTop: "var(--space-2)" }}>
            <button className="btn btn-primary btn-sm" type="button" onClick={() => setWeight("saved")}>
              네, 4.5kg이에요
            </button>
            <button className="btn btn-outline btn-sm" type="button" onClick={() => setWeight("skipped")}>
              아니에요
            </button>
          </span>
        )}
      </AiMessage>
      {weight === "saved" && (
        <SavedCard title="몸무게 1건" rows={[["몸무게", "4.5kg"]]} href="/health" hrefLabel="건강관리에서 보기·수정" deletedNote="몸무게를 삭제했어요." />
      )}
      {weight === "skipped" && <AiMessage>저장하지 않았어요. 무엇을 잰 값인지 알려주시면 다시 정리할게요.</AiMessage>}
    </>
  );
}

/** 연속 대화 사진 검색: 대화별로 조건을 유지한다 (FR-020, FR-031) */
const searchTurns = [
  { time: "오후 7:02", text: "작년 여름 사진 찾아줘", query: "작년 여름" },
  { time: "오후 7:03", text: "그중 산책한 것만", query: "작년 여름 산책" },
  { time: "오후 7:04", text: "작년 말고 올해", query: "올해 여름 산책" },
];

function SearchSession() {
  return (
    <>
      {searchTurns.map((t) => {
        const conditions = parseQuery(t.query);
        const found = photos.filter((p) => matchPhoto(p, conditions));
        return (
          <div key={t.query} className="stack">
            <UserMessage time={t.time}>{t.text}</UserMessage>
            <AiMessage>조건에 맞는 사진을 {found.length}장 찾았어요.</AiMessage>
            <div className="proposal is-saved" style={{ borderColor: "var(--color-border)" }}>
              <div className="row" aria-label="적용한 검색 조건">
                {conditions.map((c) => (
                  <span key={c.kind + c.value} className="badge badge-info">
                    {c.label}
                  </span>
                ))}
              </div>
              <div className="result-photos">
                {found.map((p) => (
                  <Link key={p.id} href={photoHref(p.id)} aria-label={`${p.comment} 사진 상세 보기`}>
                    <Polaroid photo={p} caption={p.date.slice(0, 7).replace("-", ".")} />
                  </Link>
                ))}
              </div>
            </div>
          </div>
        );
      })}
      <p className="help">
        이 대화에서는 마지막 조건을 이어서 찾아요. 새 대화를 시작하면 조건 없이 시작해요. 날짜·설명·태그·연결한 활동만 찾고 사진 속 장면은 분석하지 않아요.
      </p>
    </>
  );
}

/** 다이어리 초안 → 수정 → 승인 저장, 대규모 요청 범위 확인 (FR-045~FR-047, NFR-026) */
function DiarySession() {
  const [state, setState] = useState<"draft" | "saved" | "cancelled">("draft");
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(
    "토요일 오후, 속초에서 겨울 바다를 보며 산책했다. 일요일 아침에는 숙소 앞 모래사장을 걸었다. 초코와 함께한 짧은 겨울 여행이었다.",
  );
  const [big, setBig] = useState<"ask" | "run" | "cancelled">("ask");
  return (
    <>
      <UserMessage time="오후 8:20">지난주 여행 일지 만들어줘</UserMessage>
      <AiMessage>
        지난주(11월 30일 ~ 12월 6일)의 여행 기록으로 초안을 만들었어요. 확인하고 저장해 주세요.
      </AiMessage>
      <div className={`proposal${state === "saved" ? " is-saved" : ""}`}>
        <div className="row between">
          <span className="muted tiny num">2026.11.30 ~ 2026.12.06 · 주제: 여행</span>
          <CardStatus state={state} />
        </div>
        <strong className="section-hand">초코와 겨울 바다</strong>
        <div className="msg-photos" style={{ justifyContent: "flex-start" }}>
          {["p5", "p4"].map((id, i) => (
            <div key={id} style={{ transform: `rotate(${i ? 2 : -3}deg)` }}>
              <Polaroid photo={photoById(id)} caption={photoById(id).comment} />
            </div>
          ))}
        </div>
        {editing ? (
          <div className="field">
            <label htmlFor="draft-text">본문 수정</label>
            <textarea
              id="draft-text"
              className="input"
              rows={4}
              style={{ padding: "var(--space-3) var(--space-4)", resize: "vertical" }}
              value={text}
              onChange={(e) => setText(e.target.value)}
            />
            <div>
              <button className="btn btn-secondary btn-sm" type="button" onClick={() => setEditing(false)}>
                수정 마치기
              </button>
            </div>
          </div>
        ) : (
          <p>{text}</p>
        )}
        {state === "draft" && !editing && (
          <>
            <div className="row">
              <button className="btn btn-primary btn-sm" type="button" onClick={() => setState("saved")}>
                다이어리 저장하기
              </button>
              <button className="btn btn-secondary btn-sm" type="button" onClick={() => setEditing(true)}>
                본문 수정
              </button>
              <button className="btn btn-ghost btn-sm" type="button" onClick={() => setState("cancelled")}>
                저장 안 함
              </button>
            </div>
            <p className="help">저장하기 전에는 다이어리 목록에 나타나지 않아요. 기록에 없는 내용은 쓰지 않아요.</p>
          </>
        )}
        {state === "saved" && (
          <p className="help">
            다이어리에 저장했어요. 사진은 전용 사본으로 따로 보관해요.{" "}
            <Link href="/diary" className="link">
              다이어리 보기
            </Link>
          </p>
        )}
        {state === "cancelled" && <p className="help">초안을 저장하지 않았어요.</p>}
      </div>

      <UserMessage time="오후 8:26">처음부터 지금까지 전부 모아서 일지 만들어줘</UserMessage>
      <AiMessage>
        기록이 많아서 만들기 전에 범위를 확인할게요.
        {big === "ask" && (
          <span className="row" style={{ marginTop: "var(--space-2)" }}>
            <button className="btn btn-primary btn-sm" type="button" onClick={() => setBig("run")}>
              이 범위로 만들기
            </button>
            <button className="btn btn-outline btn-sm" type="button" onClick={() => setBig("cancelled")}>
              만들지 않기
            </button>
          </span>
        )}
      </AiMessage>
      <div className="proposal" style={{ borderStyle: "solid", borderColor: "var(--color-border)" }}>
        <Rows
          rows={[
            ["기간", "2025년 7월 12일 ~ 2026년 12월 10일"],
            ["기록", "활동 15건, 사진 13장, 건강 기록 12건"],
            ["처리", "기간을 나눠 정리한 뒤 한 편으로 합쳐요"],
          ]}
        />
      </div>
      {big === "run" && <AiMessage>기간을 나눠 정리하고 있어요. 다른 화면을 봐도 계속 만들고, 끝까지 만들지 못하면 이유를 알려드릴게요.</AiMessage>}
      {big === "cancelled" && <AiMessage>만들지 않았어요. 기간을 줄여 다시 말해 주세요.</AiMessage>}
    </>
  );
}

/** 위험 음식 질문·섭취·의심 (FR-060, FR-061, NFR-020, NFR-021) */
function FoodSession() {
  return (
    <>
      <UserMessage time="오후 1:10">강아지가 포도 먹어도 돼?</UserMessage>
      <AiMessage>
        강아지에게 포도는 주지 마세요. 건포도처럼 포도로 만든 음식도 피해 주세요. 이미 먹었다면 양과 관계없이 바로 동물병원에 연락해 주세요.
        <span className="sources">
          <span className="source-chip">
            <Icon name="file" size={12} /> 예시 출처 · 강아지 · 포도 · 2026.11 갱신
          </span>
        </span>
      </AiMessage>
      <p className="help">질문은 생활 기록으로 저장하지 않아요.</p>

      <UserMessage time="오후 1:24">초코가 포도를 먹었어</UserMessage>
      <div className="notice is-danger" role="alert">
        <Icon name="alert" />
        <div className="stack" style={{ gap: "var(--space-2)" }}>
          <strong>지금 바로 동물병원에 연락해 주세요</strong>
          <span>포도는 강아지에게 위험할 수 있어요. 집에서 토하게 하거나 약을 먹이지 말고, 먹은 시각과 양을 병원에 알려주세요.</span>
          <span className="sources" style={{ marginTop: 0 }}>
            <span className="source-chip">
              <Icon name="file" size={12} /> 예시 출처 · 강아지 · 포도 · 2026.11 갱신
            </span>
          </span>
        </div>
      </div>
      <SavedCard
        title="건강 메모 1건"
        rows={[
          ["내용", "포도를 먹었어요."],
          ["날짜", "12월 8일 (화)"],
        ]}
        href="/health"
        hrefLabel="건강관리에서 보기·수정"
        note="주의 안내와 별개로 말씀하신 사실만 저장했어요."
        deletedNote="건강 메모를 삭제했어요."
      />

      <UserMessage time="오후 1:40">아까 떨어뜨린 초콜릿도 먹었는지 모르겠어</UserMessage>
      <div className="notice is-danger" role="alert">
        <Icon name="alert" />
        <div className="stack" style={{ gap: "var(--space-2)" }}>
          <strong>먹었을 수 있다면 기다리지 말고 동물병원에 연락해 주세요</strong>
          <span>확실하지 않아 먹은 기록으로 저장하지 않았어요. 포장지에 남은 양을 확인해 병원에 함께 알려주세요.</span>
        </div>
      </div>
    </>
  );
}

/** 일정 등록, 저장 실패와 재시도 (FR-052, FR-053, NFR-029) */
function ScheduleSession() {
  return (
    <>
      <UserMessage time="오전 9:40">12월 15일 11시에 종합백신 3차 맞으러 가</UserMessage>
      <AiMessage>일정을 캘린더에 추가했어요.</AiMessage>
      <SavedCard
        title="일정 1건"
        rows={[
          ["일정", <CatChip key="c" cat="vet" dashed label="종합백신 3차" />],
          ["날짜", "2026년 12월 15일 (화) 11:00"],
          ["알림", "하루 전 오후 8시 · 앱과 이메일"],
        ]}
        href={calendarHref(schedule("s3"))}
        hrefLabel="캘린더에서 보기·수정"
        note="다녀온 뒤에는 챗봇에 글로 남겨야 병원 방문 횟수에 들어가요."
        deletedNote="일정과 예약된 알림을 삭제했어요."
      />
      <UserMessage time="오전 9:42">매주 토요일 10시에 산책 모임 있어</UserMessage>
      <SavedCard
        title="반복 일정 1건"
        startFailed
        rows={[
          ["일정", <CatChip key="c" cat="walk" dashed label="산책 모임" />],
          ["반복", "매주 토요일 10:00"],
        ]}
        href={calendarHref(schedule("s2"))}
        hrefLabel="캘린더에서 보기·수정"
        deletedNote="반복 일정을 삭제했어요."
      />
    </>
  );
}

/** 진단서: 개인정보 확인 → 추출값 검토 → 승인 (FR-015, FR-037, FR-041, FR-043, FR-044) */
function DocumentSession() {
  const [step, setStep] = useState<"mask" | "review" | "saved" | "cancelled">("mask");
  const [medicine, setMedicine] = useState("");
  const [duplicate, setDuplicate] = useState(false);
  return (
    <>
      <div className="msg msg-user">
        <span className="msg-time">오후 3:02</span>
        <div className="bubble row">
          <Icon name="file" /> 진료 문서 1장
          <span className="muted small">원본은 대화에 남지 않아요</span>
        </div>
      </div>
      <AiMessage>문서에서 글자를 읽고 전화번호와 주소를 가렸어요. 가렸는지 확실하지 않은 부분이 있어 다음 단계로 보내지 않고 기다리고 있어요.</AiMessage>

      <div className="proposal" style={step === "mask" ? undefined : { borderStyle: "solid", borderColor: "var(--color-border)" }}>
        <strong>1. 개인정보 확인</strong>
        <Rows
          rows={[
            ["가린 정보", "전화번호 1곳, 주소 1곳"],
            [
              "확인 필요",
              <span key="m" className="row" style={{ gap: 6 }}>
                “담당 김○○” <span className="badge">사람 이름일 수 있음</span>
              </span>,
            ],
          ]}
        />
        {step === "mask" ? (
          <div className="row">
            <button className="btn btn-primary btn-sm" type="button" onClick={() => setStep("review")}>
              가리고 계속하기
            </button>
            <button className="btn btn-ghost btn-sm" type="button" onClick={() => setStep("cancelled")}>
              취소
            </button>
          </div>
        ) : (
          <p className="help">{step === "cancelled" ? "취소했어요." : "이름을 가린 뒤 필요한 글자만 사용했어요."}</p>
        )}
      </div>

      {(step === "review" || step === "saved") && (
        <form
          className={`proposal${step === "saved" ? " is-saved" : ""}`}
          onSubmit={(e) => {
            e.preventDefault();
            setStep("saved");
          }}
        >
          <div className="row between">
            <strong>2. 읽은 내용 검토</strong>
            <CardStatus state={step === "saved" ? "saved" : "draft"} />
          </div>
          <Rows
            rows={[
              ["진료일", "2026년 11월 15일 (일)"],
              ["병원", "튼튼동물병원"],
              ["진료 내용", "종합백신(DHPPL) 2차 접종"],
              ["몸무게", "4.1kg"],
              [
                "처방",
                step === "saved" ? (
                  medicine || <span className="muted">미기록</span>
                ) : (
                  <span className="stack" style={{ gap: 4, width: "100%" }}>
                    <span className="badge" style={{ justifySelf: "start" }}>
                      글자가 흐려 읽지 못함 · 확인 필요
                    </span>
                    <label className="sr-only" htmlFor="doc-medicine">
                      처방 내용
                    </label>
                    <input
                      id="doc-medicine"
                      className="input"
                      placeholder="직접 입력하거나 비워두기"
                      value={medicine}
                      onChange={(e) => setMedicine(e.target.value)}
                    />
                  </span>
                ),
              ],
            ]}
          />
          {step === "review" ? (
            <>
              <div className="notice is-warm">
                <Icon name="info" />
                <label className="row" style={{ flexWrap: "nowrap", alignItems: "flex-start" }}>
                  <input type="checkbox" checked={duplicate} onChange={(e) => setDuplicate(e.target.checked)} />
                  <span>같은 날 같은 병원의 진료 기록이 이미 있어요. 중복이 아닌지 확인했어요.</span>
                </label>
              </div>
              <div className="row">
                <button className="btn btn-primary btn-sm" type="submit" disabled={!duplicate}>
                  확인하고 저장하기
                </button>
                <button className="btn btn-ghost btn-sm" type="button" onClick={() => setStep("cancelled")}>
                  저장 안 함
                </button>
              </div>
              <p className="help">비워둔 값은 미기록으로 남겨요. 추측해서 채우지 않아요.</p>
            </>
          ) : (
            <p className="help">
              진료 이력에 저장하고 원본과 임시 파일을 폐기했어요. 병원 방문 횟수는 늘어나지 않아요.{" "}
              <Link href="/health" className="link">
                건강관리 보기
              </Link>
            </p>
          )}
        </form>
      )}
      {step === "cancelled" && <AiMessage>진료 기록을 저장하지 않았어요. 원본과 임시 파일은 폐기했어요.</AiMessage>}
    </>
  );
}

export const sessionViews: Record<string, React.ComponentType> = {
  c1: RecordSession,
  c2: SearchSession,
  c3: DiarySession,
  c4: FoodSession,
  c5: ScheduleSession,
  c6: DocumentSession,
};
