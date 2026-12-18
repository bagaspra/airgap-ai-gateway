import type { Transition } from "motion/react";

/**
 * Apple WWDC "Designing Fluid Interfaces" spring presets:
 * - Critically damped (`bounce: 0`, damping ratio 1.0) for default transitions.
 * - Slight bounce (`bounce: 0.18`) reserved for momentum/flick interactions.
 */
export const SPRING_CRITICALLY_DAMPED: Transition = {
  type: "spring",
  bounce: 0,
  duration: 0.36,
};

export const SPRING_SNAPPY: Transition = {
  type: "spring",
  bounce: 0,
  duration: 0.26,
};

export const SPRING_MOMENTUM: Transition = {
  type: "spring",
  bounce: 0.18,
  duration: 0.4,
};

/**
 * Apple's exponential-decay momentum projection function (WWDC 2018 sample code):
 * `project(initialVelocity /* px/s * /, decelerationRate = 0.998)`
 */
export function projectMomentum(
  initialVelocityPxPerSec: number,
  decelerationRate = 0.994
): number {
  return ((initialVelocityPxPerSec / 1000) * decelerationRate) / (1 - decelerationRate);
}

/**
 * Progressive boundary resistance (Apple §9: Rubber-banding).
 */
export function rubberband(overshoot: number, dimension: number, constant = 0.55): number {
  if (dimension <= 0) return 0;
  return (overshoot * dimension * constant) / (dimension + constant * Math.abs(overshoot));
}
