import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ProtectedRoute } from "../components/auth/ProtectedRoute";
import { AuthProvider, useAuth } from "./AuthContext";
import { LoginPage } from "../pages/LoginPage";
import { careerosApi } from "../services/api";

vi.mock("../services/api", async () => {
  const actual = await vi.importActual<typeof import("../services/api")>("../services/api");
  return {
    ...actual,
    careerosApi: {
      ...actual.careerosApi,
      getMe: vi.fn(),
      login: vi.fn(),
      logout: vi.fn(),
    },
  };
});

function DashboardStub() {
  const { user, logout } = useAuth();
  return (
    <div>
      <span>Protected Dashboard for {user?.email}</span>
      <button type="button" onClick={() => void logout()}>
        Sign Out
      </button>
    </div>
  );
}

describe("Auth flow and protected routes", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    cleanup();
  });

  it("redirects unauthenticated user to login page", async () => {
    vi.mocked(careerosApi.getMe).mockRejectedValueOnce(new Error("Unauthorized"));

    render(
      <AuthProvider>
        <MemoryRouter initialEntries={["/"]}>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route
              path="/"
              element={
                <ProtectedRoute>
                  <DashboardStub />
                </ProtectedRoute>
              }
            />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Secure Owner Sign In")).toBeTruthy();
    });
  });

  it("allows login and logout through AuthContext", async () => {
    const mockUser = {
      id: "u-1",
      email: "owner@example.com",
      username: "owner",
      role: "OWNER",
      is_active: true,
      created_at: "2026-12-26T00:00:00Z",
      last_login_at: null,
    };
    vi.mocked(careerosApi.getMe).mockRejectedValueOnce(new Error("Unauthorized"));
    vi.mocked(careerosApi.login).mockResolvedValueOnce({
      user: mockUser,
      session_expires_at: "2026-12-27T00:00:00Z",
      csrf_token: "csrf-123",
    });
    vi.mocked(careerosApi.logout).mockResolvedValueOnce(undefined);

    render(
      <AuthProvider>
        <MemoryRouter initialEntries={["/"]}>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route
              path="/"
              element={
                <ProtectedRoute>
                  <DashboardStub />
                </ProtectedRoute>
              }
            />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );

    await waitFor(() => expect(screen.getByLabelText("Email or Username")).toBeTruthy());

    fireEvent.change(screen.getByLabelText("Email or Username"), {
      target: { value: "owner@example.com" },
    });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "StrongOwnerPassword!2026" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Sign In/i }));

    await waitFor(() => {
      expect(screen.getByText("Protected Dashboard for owner@example.com")).toBeTruthy();
    });

    fireEvent.click(screen.getByRole("button", { name: /Sign Out/i }));

    await waitFor(() => {
      expect(screen.getByText("Secure Owner Sign In")).toBeTruthy();
    });
  });

  it("shows protected content when session is active", async () => {
    vi.mocked(careerosApi.getMe).mockResolvedValueOnce({
      id: "u-1",
      email: "owner@example.com",
      username: "owner",
      role: "OWNER",
      is_active: true,
      created_at: "2026-12-26T00:00:00Z",
      last_login_at: null,
    });

    render(
      <AuthProvider>
        <MemoryRouter initialEntries={["/"]}>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route
              path="/"
              element={
                <ProtectedRoute>
                  <DashboardStub />
                </ProtectedRoute>
              }
            />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Protected Dashboard for owner@example.com")).toBeTruthy();
    });
  });
});

