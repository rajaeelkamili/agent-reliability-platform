import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import SignIn from "./SignIn";
import { api, clearStoredApiKey, setStoredApiKey } from "../lib/api";

vi.mock("../lib/api", () => ({
  api: vi.fn(),
  clearStoredApiKey: vi.fn(),
  setStoredApiKey: vi.fn(),
}));

const reload = vi.fn();
const originalLocation = window.location;

describe("SignIn", () => {
  beforeEach(() => {
    Object.defineProperty(window, "location", {
      configurable: true,
      value: { ...originalLocation, reload },
    });
  });

  afterEach(() => {
    Object.defineProperty(window, "location", {
      configurable: true,
      value: originalLocation,
    });
  });

  it("keeps Continue disabled until a key is entered", async () => {
    const user = userEvent.setup();
    render(<SignIn />);

    const button = screen.getByRole("button", { name: /continue/i });
    expect(button).toBeDisabled();

    await user.type(screen.getByLabelText("API key"), "   ");
    expect(button).toBeDisabled();

    await user.type(screen.getByLabelText("API key"), "aeth_trimmed");
    expect(button).toBeEnabled();
  });

  it("stores the trimmed key, verifies it and reloads the console", async () => {
    const user = userEvent.setup();
    vi.mocked(api).mockResolvedValue({});
    render(<SignIn />);

    await user.type(screen.getByLabelText("API key"), "  aeth_good  ");
    await user.click(screen.getByRole("button", { name: /continue/i }));

    expect(setStoredApiKey).toHaveBeenCalledWith("aeth_good");
    expect(api).toHaveBeenCalledWith("/auth/me");
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("clears a rejected key and shows the server message", async () => {
    const user = userEvent.setup();
    vi.mocked(api).mockRejectedValue(new Error("Invalid or revoked API key"));
    render(<SignIn />);

    await user.type(screen.getByLabelText("API key"), "aeth_bad");
    await user.click(screen.getByRole("button", { name: /continue/i }));

    expect(await screen.findByText("Invalid or revoked API key")).toBeInTheDocument();
    expect(clearStoredApiKey).toHaveBeenCalled();
    expect(reload).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: /continue/i })).toBeEnabled();
  });
});
