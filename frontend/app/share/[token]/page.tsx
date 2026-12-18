"use client";

import { use, useEffect, useState } from "react";
import { Mascot } from "../../_components/ui";
import { ApiError, get } from "../../_lib/api";

type PhotoShare = { image_url: string; comment: string | null; activity_date: string | null; tags: string[] | null; pet_name: string | null; expires_at: string };
type DiaryShare = { target_type: "diary"; title: string | null; paragraphs: string[] | null; photo_urls: string[]; expires_at: string };

type Share = { kind: "photo"; value: PhotoShare } | { kind: "diary"; value: DiaryShare };

export default function SharePage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = use(params);
  const [share, setShare] = useState<Share | null>(null); const [error, setError] = useState("");
  useEffect(() => {
    const encoded = encodeURIComponent(token);
    get<PhotoShare>(`/public/shares/${encoded}`)
      .then((value) => setShare({ kind: "photo", value }))
      .catch((e) => {
        if (!(e instanceof ApiError) || e.status !== 404) throw e;
        return get<DiaryShare>(`/public/diary-shares/${encoded}`).then((value) => setShare({ kind: "diary", value }));
      })
      .catch((e) => setError(e instanceof ApiError && e.status === 404 ? "만료됐거나 해제된 링크예요." : "불러오지 못했어요."));
  }, [token]);
  return <main className="content" style={{ maxWidth: 620, margin: "0 auto" }}><div className="stack" style={{ alignItems: "center" }}>
    <Mascot size={48} />
    {error && <p role="alert">{error}</p>}
    {share?.kind === "photo" && <figure className="polaroid" style={{ margin: 0 }}>
      {/* eslint-disable-next-line @next/next/no-img-element -- signed URL of our backend */}
      <img src={share.value.image_url} alt={share.value.comment ?? "공유된 사진"} style={{ width: "100%", borderRadius: "var(--radius-sm)" }} />
      <figcaption className="polaroid-cap">{[share.value.pet_name, share.value.activity_date, share.value.comment].filter(Boolean).join(" · ")}</figcaption>
      {share.value.tags && share.value.tags.length > 0 && <p className="help">{share.value.tags.map((t) => `#${t}`).join(" ")}</p>}
    </figure>}
    {share?.kind === "diary" && <article className="card card-lg stack" style={{ width: "100%" }}>
      {share.value.title && <h1>{share.value.title}</h1>}
      <div className="row" style={{ flexWrap: "wrap" }}>{share.value.photo_urls.map((url, index) => <figure className="polaroid" key={url} style={{ width: 220 }}>
        {/* eslint-disable-next-line @next/next/no-img-element -- scope-checked public share image */}
        <img src={url} alt={`공유된 사진 ${index + 1}`} style={{ width: "100%" }} />
      </figure>)}</div>
      {share.value.paragraphs?.map((paragraph, index) => <p key={index} style={{ whiteSpace: "pre-wrap" }}>{paragraph}</p>)}
    </article>}
  </div></main>;
}
