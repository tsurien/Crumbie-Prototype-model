"use client";

import { useState } from "react";
import { Modal } from "../../../_components/ui";
import { ApiError } from "../../../_lib/api";

export type Field = { name: string; label: string; type: "text" | "date" | "number"; value: string; required?: boolean; help?: string };

/** 건강 기록 수정 폼. 어떤 값을 고치는지는 호출하는 쪽이 fields로 정한다. */
export function EditModal({
  title,
  fields,
  onSave,
  onClose,
}: {
  title: string;
  fields: Field[];
  onSave: (values: Record<string, string>) => Promise<void>;
  onClose: () => void;
}) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [values, setValues] = useState(() => Object.fromEntries(fields.map((f) => [f.name, f.value])));
  return (
    <Modal label={title} onClose={onClose}>
      <h2>{title}</h2>
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          setBusy(true);
          setError("");
          onSave(values)
            .then(onClose)
            .catch((err) => {
              setError(err instanceof ApiError || err instanceof Error ? err.message : "저장하지 못했어요.");
              setBusy(false);
            });
        }}
      >
        {fields.map((f) => (
          <div className="field" key={f.name}>
            <label htmlFor={`edit-${f.name}`}>{f.label}</label>
            <input
              id={`edit-${f.name}`}
              className="input"
              type={f.type}
              required={f.required}
              {...(f.type === "number" ? { step: "0.01", min: "0.05" } : {})}
              value={values[f.name]}
              onChange={(e) => setValues({ ...values, [f.name]: e.target.value })}
            />
            {f.help && <span className="help">{f.help}</span>}
          </div>
        ))}
        {error && (
          <p className="help is-error" role="alert">
            {error}
          </p>
        )}
        <div className="row" style={{ justifyContent: "flex-end" }}>
          <button className="btn btn-ghost" type="button" onClick={onClose}>
            취소
          </button>
          <button className="btn btn-primary" type="submit" disabled={busy}>
            저장하기
          </button>
        </div>
      </form>
    </Modal>
  );
}
