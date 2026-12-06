import type { Move } from "../api/types";

export interface JobShare {
  operationId: number;
  share: number;
  isNew: boolean;
}

export interface MoveInstruction {
  workerId: string;
  workerName: string;
  usualJobs: number[];
  jobs: JobShare[];
  /** First step of the new arrangement, used to list moves in walking order. */
  firstStep: number;
}

const entries = (shares: Record<string, number>) =>
  Object.entries(shares).map(([id, share]) => [Number(id), share] as const);

/** Turns a move from the API into what the supervisor needs to tell the worker. */
export function toInstruction(move: Move): MoveInstruction {
  const usualJobs = entries(move.before).map(([id]) => id);
  const jobs = entries(move.after)
    .map(([operationId, share]) => ({ operationId, share, isNew: !usualJobs.includes(operationId) }))
    .sort((a, b) => a.operationId - b.operationId);
  return {
    workerId: move.worker_id,
    workerName: move.worker_name,
    usualJobs,
    jobs,
    firstStep: jobs[0]?.operationId ?? Number.POSITIVE_INFINITY,
  };
}

/** Moves sorted along the line, so the supervisor can walk it once from start to end. */
export function instructionsInWalkingOrder(moves: Move[]): MoveInstruction[] {
  return moves.map(toInstruction).sort((a, b) => a.firstStep - b.firstStep);
}
