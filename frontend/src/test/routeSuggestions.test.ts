import { expect, it } from "vitest";
import { suggestRoutes } from "../app/routeSuggestions";

it("orders close routes by edit distance", () => {
  expect(suggestRoutes("/SETINGS/", ["/seating", "/settings"])).toEqual([
    "/settings",
    "/seating",
  ]);
});

it("returns at most three distinct links", () => {
  expect(
    suggestRoutes("/books", ["/book", "/book", "/looks", "/cooks", "/hooks"]),
  ).toEqual(["/book", "/looks", "/cooks"]);
});

it("rejects unrelated routes, wildcards and unresolved parameters", () => {
  expect(
    suggestRoutes("/docs/x", ["/docs/*", "/docs/:x", "/dashboard"]),
  ).toEqual([]);
});

it.each(["", "/", "   "])(
  "returns no suggestions for empty input %j",
  (input) => {
    expect(suggestRoutes(input, ["/", "/a"])).toEqual([]);
  },
);
