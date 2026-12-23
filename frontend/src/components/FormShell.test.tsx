import { afterEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { api } from "../lib/api";
import { renderWithProviders } from "../test/utils";
import { FormShell, useServerSubmit } from "./FormShell";
import { TextInput } from "./ui";

const schema = z.object({ title: z.string().min(3, "Title must be at least 3 characters"), code: z.string() });
type V = z.infer<typeof schema>;

function DemoForm({ onDone }: { onDone: () => void }) {
  const form = useForm<V>({ resolver: zodResolver(schema), defaultValues: { title: "", code: "" } });
  const { onSubmit, formErrors, submitting } = useServerSubmit(form, ["title", "code"], (v) => api.post("/programs", v), onDone, "Saved");
  return (
    <FormShell onSubmit={onSubmit} submitting={submitting} submitLabel="Save" formErrors={formErrors} cancelTo="/">
      <TextInput label="Title" {...form.register("title")} error={form.formState.errors.title?.message} />
      <TextInput label="Code" {...form.register("code")} error={form.formState.errors.code?.message} />
    </FormShell>
  );
}

describe("form with server validation", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("blocks submission with client-side errors", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    renderWithProviders(<DemoForm onDone={() => {}} />);
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Title must be at least 3 characters")).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("maps server field_errors onto inputs and shows unmatched ones at form level", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ code: "validation_error", message: "Check the highlighted fields", field_errors: { code: "Code already used", owner_id: "Owner is inactive" }, request_id: "r1" }), {
          status: 422,
          headers: { "Content-Type": "application/json" },
        }),
      ),
    );
    const onDone = vi.fn();
    renderWithProviders(<DemoForm onDone={onDone} />);
    await userEvent.type(screen.getByLabelText("Title"), "Ladder inspections");
    await userEvent.type(screen.getByLabelText("Code"), "PRG-001");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Code already used")).toBeInTheDocument();
    expect(screen.getByLabelText("Code")).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByText("owner id: Owner is inactive")).toBeInTheDocument();
    expect(onDone).not.toHaveBeenCalled();
  });

  it("calls onDone after a successful submit", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ id: "1" }), { status: 201, headers: { "Content-Type": "application/json" } })));
    const onDone = vi.fn();
    renderWithProviders(<DemoForm onDone={onDone} />);
    await userEvent.type(screen.getByLabelText("Title"), "Valid title");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onDone).toHaveBeenCalledWith({ id: "1" }));
  });
});
