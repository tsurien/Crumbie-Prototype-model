// 오토힐링(컨테이너 HEALTHCHECK, ALB/ECS 헬스체크)에서 사용하는 엔드포인트
export const dynamic = "force-dynamic";

export function GET() {
  return Response.json({ status: "ok" });
}
