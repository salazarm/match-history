import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { ActionAbility } from "./ActionAbility";

it("shows the same spell for a named cast and its recorded hit effect", () => {
  const { rerender } = render(
    <ActionAbility champion="Pyke" name="Death from Below" fallback="Unidentified cast" />,
  );
  const cast = screen.getByRole("button", { name: /death from below/i });
  const image = cast.querySelector("img")?.getAttribute("src");
  expect(image).toBe("/assets/loadouts/ability-spell-PykeR.png");
  fireEvent.click(cast);
  expect(cast.getAttribute("aria-expanded")).toBe("true");
  expect(screen.getByText(/executes low health enemies/)).toBeTruthy();

  rerender(<ActionAbility champion="Pyke" effect="PykeR" fallback="Unidentified hit" />);
  expect(
    screen
      .getByRole("button", { name: /death from below/i })
      .querySelector("img")
      ?.getAttribute("src"),
  ).toBe(image);

  rerender(<ActionAbility champion="Ivern" effect="PykeR" fallback="Unidentified hit" />);
  expect(screen.queryByRole("button")).toBeNull();
});
