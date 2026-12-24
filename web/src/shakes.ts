/** What one way of shaking does, in plain words. across, down: share of the weight that moves that way; turns: how much of it is twisting. */
export function shakes(across: number, down: number, turns: number): string {
  if (turns > 0.75) return 'Twists'
  const way = across > 4 * down ? 'Sways across' : down > 4 * across ? 'Sways down the plan' : 'Sways both ways'
  return turns > 0.25 ? `${way} and twists` : way
}
