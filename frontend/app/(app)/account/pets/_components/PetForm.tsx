"use client";

import { useState } from "react";
import { ApiError } from "../../../../_lib/api";
import { monthsSince, speciesEmoji, speciesLabel, todayKst, type AgeUnit, type Pet } from "../../../../_mock/data";

/** 반려동물 등록·정보 수정 폼 (FR-008). 이름·종류·나이는 필수, 생년월일은 선택 */
export function PetForm({ pet, onSave, onCancel }: { pet?: Pet; onSave: (pet: Pet) => void | Promise<void>; onCancel?: () => void }) {
  const [name, setName] = useState(pet?.name ?? "");
  const [species, setSpecies] = useState<Pet["species"] | null>(pet?.species ?? null);
  const [age, setAge] = useState(pet ? String(pet.age) : "");
  const [unit, setUnit] = useState<AgeUnit>(pet?.ageUnit ?? "year");
  const [birth, setBirth] = useState(pet?.birth ?? "");
  const [adoption, setAdoption] = useState(pet?.adoption ?? "");

  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const today = todayKst();

  const months = birth ? monthsSince(birth, today) : null;
  const fromBirth = months === null ? null : unit === "year" ? Math.floor(months / 12) : months;
  const mismatch = fromBirth !== null && age !== "" && fromBirth !== Number(age);
  const adoptionInvalid = Boolean(adoption && (adoption >= today || (birth && adoption < birth)));
  const ready = name.trim() !== "" && species !== null && age !== "" && !mismatch && !adoptionInvalid;

  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        if (!ready || !species) return;
        const ageChanged = !pet || pet.age !== Number(age) || pet.ageUnit !== unit;
        setBusy(true);
        setError("");
        Promise.resolve(
          onSave({
            name: name.trim(),
            species,
            age: Number(age),
            ageUnit: unit,
            ageBaseDate: ageChanged ? today : pet.ageBaseDate,
            birth: birth || null,
            adoption: adoption || null,
            status: pet?.status ?? "living",
          }),
        )
          .catch((err) => setError(err instanceof ApiError ? err.message : "저장하지 못했어요. 다시 시도해 주세요."))
          .finally(() => setBusy(false));
      }}
    >
      <div className="field">
        <label htmlFor="pet-name">이름 (필수)</label>
        <input id="pet-name" className="input" required value={name} onChange={(e) => setName(e.target.value)} />
      </div>
      <div className="field">
        <span className="small" style={{ fontWeight: 700 }} id="species-label">
          종류 (필수)
        </span>
        <div className="grid-2" role="radiogroup" aria-labelledby="species-label">
          {(["dog", "cat"] as const).map((s) => (
            <button key={s} type="button" role="radio" aria-checked={species === s} className="radio-card" onClick={() => setSpecies(s)}>
              <span aria-hidden="true">{speciesEmoji[s]}</span>
              <strong>{speciesLabel[s]}</strong>
            </button>
          ))}
        </div>
      </div>
      <div className="field">
        <label htmlFor="pet-age">나이 (필수)</label>
        <div className="row" style={{ flexWrap: "nowrap" }}>
          <input
            id="pet-age"
            className="input"
            type="number"
            min={0}
            step={1}
            required
            value={age}
            onChange={(e) => setAge(e.target.value)}
            aria-describedby="age-help"
            aria-invalid={mismatch}
          />
          <div className="seg" role="group" aria-label="나이 단위" style={{ flex: "none" }}>
            <button type="button" aria-pressed={unit === "year"} onClick={() => setUnit("year")}>
              세
            </button>
            <button type="button" aria-pressed={unit === "month"} onClick={() => setUnit("month")}>
              개월
            </button>
          </div>
        </div>
        <span id="age-help" className="help">
          생년월일을 모르면 오늘을 기준으로 나이를 저장해요. 시간이 지나면 “약 N살”처럼 표시해요.
        </span>
      </div>
      <div className="field">
        <label htmlFor="pet-birth">생년월일 (선택)</label>
        <input id="pet-birth" className="input" type="date" max={today} value={birth} onChange={(e) => setBirth(e.target.value)} />
        {mismatch && (
          <span className="help is-error" role="alert">
            생년월일로 계산하면 {fromBirth}
            {unit === "year" ? "살" : "개월"}예요. 나이나 생년월일을 확인해 주세요.
          </span>
        )}
      </div>
      <div className="field">
        <label htmlFor="pet-adoption">입양일 (선택)</label>
        <input id="pet-adoption" className="input" type="date" max={today} value={adoption} onChange={(e) => setAdoption(e.target.value)} />
        <span className={`help${adoptionInvalid ? " is-error" : ""}`} role={adoptionInvalid ? "alert" : undefined}>
          {adoptionInvalid ? "입양일은 생년월일 이후, 오늘보다 이전 날짜여야 해요." : "입양일은 나이 계산에는 쓰지 않고 기념일 알림(P1)에 사용해요."}
        </span>
      </div>
      {error && (
        <p className="help is-error" role="alert">
          {error}
        </p>
      )}
      <div className="row" style={{ justifyContent: "flex-end" }}>
        {onCancel && (
          <button className="btn btn-ghost" type="button" onClick={onCancel}>
            취소
          </button>
        )}
        <button className="btn btn-primary" type="submit" disabled={!ready || busy}>
          {pet ? "저장하기" : "등록하기"}
        </button>
      </div>
    </form>
  );
}
