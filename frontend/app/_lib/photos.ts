import type { Photo } from "../_mock/data";
import type { PhotoOut } from "./types";

/** API photo → the screen's Photo shape. Dates are shown as YYYY-MM-DD. */
export function toPhoto(p: PhotoOut): Photo {
  return {
    id: p.id,
    date: p.activity_date,
    takenAt: p.taken_at ? p.taken_at.slice(0, 10) : null,
    postedAt: p.posted_at.slice(0, 10),
    dateSource: p.activity_date_source,
    activityId: p.activity_id,
    comment: p.comment,
    tags: p.tags,
    hue: 210,
    scene: "",
    url: p.url,
    thumbUrl: p.thumbnail_url,
    activity: p.activity ? { id: p.activity.id, type: p.activity.type, title: p.activity.title, date: p.activity.occurred_on } : null,
  };
}
