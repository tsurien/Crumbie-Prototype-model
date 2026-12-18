"use client";

import { useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { ApiError, get, patch, post, put } from "../_lib/api";
import type { AuthResponse, Me, PetCreate, PetOut } from "../_lib/types";
import { type Pet, type PetStatus } from "../_mock/data";

/**
 * Session and pet state shared by all screens.
 * - Login, signup, logout, account email/password and the pet (create/update) are real API calls.
 * - Pet status change, permanent delete and withdrawal have no API yet and stay mock.
 */
type Auth = "loading" | "in" | "out";

type MockState = {
  auth: Auth;
  pet: Pet | null;
  petId: string | null;
  /** Whether a pet has ever been registered on this account (FR-005, FR-009) */
  everRegistered: boolean;
  /** Just withdrew (login screen hint, FR-004) */
  withdrawn: boolean;
  email: string;
  notificationEmail: string | null;
  notificationEmailVerified: boolean;
  unreadCount: number;
  refreshUnread: () => Promise<void>;
  refreshAccount: () => Promise<void>;
  login: (email: string, password: string) => Promise<void>;
  signup: (email: string, password: string, passwordConfirm: string) => Promise<void>;
  logout: () => Promise<void>;
  withdraw: () => Promise<void>;
  changeEmail: (newEmail: string, currentPassword: string) => Promise<void>;
  changePassword: (current: string, next: string, confirm: string) => Promise<void>;
  savePet: (pet: Pet) => Promise<void>;
  /** mock only: no API yet */
  setPetStatus: (status: PetStatus) => void;
  deletePet: () => void;
};

const Ctx = createContext<MockState | null>(null);

const toPet = (p: PetOut, status: PetStatus): Pet => ({
  name: p.name,
  species: p.species,
  age: p.age_value,
  ageUnit: p.age_unit,
  ageBaseDate: p.age_reference_date,
  birth: p.birth_date,
  adoption: p.adoption_date,
  status,
});

export function MockStateProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [auth, setAuth] = useState<Auth>("loading");
  const [me, setMe] = useState<Me | null>(null);
  const [petOut, setPetOut] = useState<PetOut | null>(null);
  const [petStatus, setStatus] = useState<PetStatus>("living");
  const [everRegistered, setEverRegistered] = useState(false);
  const [withdrawn, setWithdrawn] = useState(false);
  const [unreadCount, setUnreadCount] = useState(0);
  const refreshUnread = useCallback(async () => {
    const result = await get<{ count: number }>("/notifications/unread-count");
    setUnreadCount(result.count);
  }, []);
  const refreshAccount = useCallback(async () => setMe(await get<Me>("/me")), []);

  const load = useCallback(async () => {
    const user = await get<Me>("/me");
    const pets = await get<{ items: PetOut[] }>("/pets");
    setMe(user);
    setPetOut(pets.items[0] ?? null);
    setEverRegistered(pets.items.length > 0);
    setAuth("in");
  }, []);

  useEffect(() => {
    load().catch((e) => {
      if (e instanceof ApiError && e.status !== 401) console.error(e);
      setAuth("out");
    });
  }, [load]);

  useEffect(() => {
    if (auth !== "in") return;
    void refreshUnread().catch(() => undefined);
    const timer = window.setInterval(() => void refreshUnread().catch(() => undefined), 30000);
    return () => window.clearInterval(timer);
  }, [auth, refreshUnread]);

  const afterAuth = async (res: AuthResponse) => {
    setWithdrawn(false);
    setStatus("living");
    await load();
    return res;
  };

  const value: MockState = {
    auth,
    pet: petOut ? toPet(petOut, petStatus) : null,
    petId: petOut?.id ?? null,
    everRegistered,
    withdrawn,
    email: me?.login_email ?? "",
    notificationEmail: me?.notification_email ?? null,
    notificationEmailVerified: me?.notification_email_verified ?? false,
    unreadCount,
    refreshUnread,
    refreshAccount,
    login: async (email, password) => {
      await afterAuth(await post<AuthResponse>("/auth/login", { email, password }));
    },
    signup: async (email, password, passwordConfirm) => {
      await afterAuth(await post<AuthResponse>("/auth/signup", { email, password, password_confirm: passwordConfirm }));
    },
    logout: async () => {
      try {
        await post("/auth/logout");
      } catch {
        /* the cookies are cleared server-side even if this fails; leave anyway */
      }
      setMe(null);
      setPetOut(null);
      setAuth("out");
      router.push("/login");
    },
    // mock: there is no withdrawal API yet, so this only signs out
    withdraw: async () => {
      try {
        await post("/auth/logout");
      } catch {
        /* ignore */
      }
      setMe(null);
      setPetOut(null);
      setWithdrawn(true);
      setAuth("out");
    },
    changeEmail: async (newEmail, currentPassword) => {
      setMe(await put<Me>("/me/login-email", { new_email: newEmail, current_password: currentPassword }));
    },
    changePassword: async (current, next, confirm) => {
      await put("/me/password", { current_password: current, new_password: next, new_password_confirm: confirm });
    },
    savePet: async (next) => {
      const body: PetCreate = {
        name: next.name,
        species: next.species,
        age_value: next.age,
        age_unit: next.ageUnit,
        birth_date: next.birth,
        adoption_date: next.adoption,
      };
      const saved = petOut ? await patch<PetOut>(`/pets/${petOut.id}`, body) : await post<PetOut>("/pets", body);
      setPetOut(saved);
      setEverRegistered(true);
    },
    setPetStatus: setStatus,
    deletePet: () => {
      setPetOut(null);
      setUnreadCount(0);
    },
  };

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useMockState() {
  const v = useContext(Ctx);
  if (!v) throw new Error("MockStateProvider 안에서만 쓸 수 있어요.");
  return v;
}

/** 등록된 반려동물. AppShell이 미등록 상태를 먼저 걸러 주는 화면에서만 쓴다. */
export function usePet(): Pet {
  const { pet } = useMockState();
  if (!pet) throw new Error("등록된 반려동물이 없어요.");
  return pet;
}

/** 사진·챗봇 등 API 호출에 쓰는 반려동물 id. 로그인·등록 확인 뒤 화면에서만 쓴다. */
export function usePetId(): string {
  const { petId } = useMockState();
  if (!petId) throw new Error("등록된 반려동물이 없어요.");
  return petId;
}
