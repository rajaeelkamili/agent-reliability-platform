import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { Pagination } from "./Pagination";

describe("Pagination", () => {
  it("renders the visible range and page count", () => {
    render(<Pagination page={1} pageSize={10} total={23} onPage={() => {}} />);

    expect(screen.getByText("11–20 of 23 rows")).toBeInTheDocument();
    expect(screen.getByText("2 / 3")).toBeInTheDocument();
  });

  it("navigates with the previous and next controls", async () => {
    const onPage = vi.fn();
    const user = userEvent.setup();

    const { rerender } = render(
      <Pagination page={0} pageSize={10} total={23} onPage={onPage} />,
    );

    expect(screen.getByRole("button", { name: "Previous page" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Next page" }));
    expect(onPage).toHaveBeenCalledWith(1);

    rerender(<Pagination page={2} pageSize={10} total={23} onPage={onPage} />);
    expect(screen.getByRole("button", { name: "Next page" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Previous page" }));
    expect(onPage).toHaveBeenCalledWith(1);
  });

  it("shows an empty range without navigating", () => {
    render(<Pagination page={0} pageSize={10} total={0} onPage={() => {}} />);

    expect(screen.getByText("0 of 0 rows")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Next page" })).toBeDisabled();
  });
});
