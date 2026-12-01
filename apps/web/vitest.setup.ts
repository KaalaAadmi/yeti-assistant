import "@testing-library/jest-dom/vitest";

// jsdom has no canvas; the orbs draw on one. Drawing is not what the tests check.
HTMLCanvasElement.prototype.getContext = (() => null) as typeof HTMLCanvasElement.prototype.getContext;
