import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Pagination, StatusBadge } from "./ui";
import { DiffView } from "./domain";
import { lineDiff } from "../lib/diff";
import { toneFor } from "../lib/status";

describe("StatusBadge", () => {
  it("shows a human label", () => {
    render(<StatusBadge status="evidence_submitted" />);
    expect(screen.getByText("Evidence submitted")).toBeInTheDocument();
  });

  it("adds a text overdue indicator (not colour alone)", () => {
    render(<StatusBadge status="open" overdue />);
    expect(screen.getByText("Open")).toBeInTheDocument();
    expect(screen.getByText("Overdue")).toBeInTheDocument();
  });

  it("maps statuses to semantic tones", () => {
    expect(toneFor("verified")).toBe("success");
    expect(toneFor("rejected")).toBe("danger");
    expect(toneFor("something_new")).toBe("neutral");
  });
});

describe("DiffView", () => {
  it("renders added and removed lines with +/− markers", () => {
    const { container } = render(<DiffView lines={lineDiff("keep\nold line", "keep\nnew line")} fromLabel="v1" toLabel="v2" />);
    expect(container.querySelectorAll('tr[data-kind="added"]')).toHaveLength(1);
    expect(container.querySelectorAll('tr[data-kind="removed"]')).toHaveLength(1);
    expect(container.querySelectorAll('tr[data-kind="same"]')).toHaveLength(1);
    expect(screen.getByLabelText("added")).toHaveTextContent("+");
    expect(screen.getByLabelText("removed")).toHaveTextContent("−");
    expect(screen.getByText(/Line differences from v1 to v2/)).toBeInTheDocument();
  });

  it("accepts server diff kinds and shows an empty state when identical", () => {
    const { rerender, container } = render(<DiffView lines={[{ kind: "insert", old_number: null, new_number: 1, text: "x" }]} fromLabel="a" toLabel="b" />);
    expect(container.querySelector('tr[data-kind="added"]')).not.toBeNull();
    rerender(<DiffView lines={[]} fromLabel="a" toLabel="b" />);
    expect(screen.getByText("No differences")).toBeInTheDocument();
  });
});

describe("Pagination", () => {
  it("shows the range and pages", async () => {
    const onPage = vi.fn();
    render(<Pagination page={2} pageSize={25} total={60} onPage={onPage} />);
    expect(screen.getByText("Page 2 of 3")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Next/ }));
    expect(onPage).toHaveBeenCalledWith(3);
  });

  it("disables previous on the first page", () => {
    render(<Pagination page={1} pageSize={25} total={10} onPage={() => {}} />);
    expect(screen.getByRole("button", { name: /Previous/ })).toBeDisabled();
    expect(screen.getByRole("button", { name: /Next/ })).toBeDisabled();
  });
});
