import { describe, expect, it } from "vitest";
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithProviders } from "../../test/utils";
import { MetricCard } from "./DashboardPage";
import type { MetricOut } from "../../lib/types";

const base: MetricOut = {
  key: "acceptance_rate",
  label: "Evidence acceptance rate",
  value: null,
  display: "N/A",
  definition: "Accepted occurrences divided by occurrences due in the period.",
  semantics: "period",
  numerator: null,
  denominator: null,
  link: "/app/obligations?view=occurrences",
  note: null,
};

describe("MetricCard", () => {
  it("renders N/A with an explanation instead of 0% when there is no denominator", () => {
    renderWithProviders(<MetricCard m={base} />);
    expect(screen.getByTestId("metric-acceptance_rate")).toHaveTextContent("N/A");
    expect(screen.getByText(/no eligible records/)).toBeInTheDocument();
    expect(screen.queryByText("0%")).not.toBeInTheDocument();
  });

  it("shows numerator/denominator, semantics badge and a drill-down link", () => {
    renderWithProviders(<MetricCard m={{ ...base, value: 75, display: "75%", numerator: 3, denominator: 4, semantics: "as_of_now" }} />);
    expect(screen.getByText("3 of 4")).toBeInTheDocument();
    expect(screen.getByText("As of now")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Open the filtered register/ })).toHaveAttribute("href", "/app/obligations?view=occurrences");
    expect(screen.queryByText(/no eligible records/)).not.toBeInTheDocument();
  });

  it("toggles the definition", async () => {
    renderWithProviders(<MetricCard m={base} />);
    const btn = screen.getByRole("button", { name: "Definition of Evidence acceptance rate" });
    expect(btn).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(btn);
    expect(screen.getByText(/Accepted occurrences divided/)).toBeInTheDocument();
  });
});
