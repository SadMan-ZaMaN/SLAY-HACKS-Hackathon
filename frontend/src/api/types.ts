// Friendly names for the types generated from the backend (schema.ts).
// Regenerate schema.ts with `npm run gen:api` whenever the backend API changes.
import type { components } from "./schema";

type Schemas = components["schemas"];

export type Style = Schemas["Style"];
export type Operation = Schemas["Operation"];
// The screens get each worker's name and role, never their speed (see LineOnScreen in main.py).
export type Line = Schemas["LineOnScreen"];
export type Worker = Schemas["WorkerOnScreen"];
export type LineOverview = Schemas["LineOverview"];
export type PlanRequest = Schemas["PlanRequest"];
export type PlanResponse = Schemas["PlanResponse"];
export type PlanMetrics = Schemas["PlanMetrics"];
export type OperationCapacity = Schemas["OperationCapacity"];
export type Move = Schemas["Move"];
export type LinePlan = Schemas["LinePlan"];
export type SheetRequest = Schemas["SheetRequest"];
export type DayRecord = Schemas["DayRecord"];
export type PlanRecord = Schemas["PlanRecord"];
export type HourRecord = Schemas["HourRecord"];
export type StepCount = Schemas["StepCount"];
export type StartDayRequest = Schemas["StartDayRequest"];
export type SaveHourRequest = Schemas["SaveHourRequest"];
export type PhotoReview = Schemas["PhotoReview"];
export type HourReview = Schemas["HourReview"];
export type ReviewCell = Schemas["ReviewCell"];
export type DayAnalysis = Schemas["DayAnalysis"];
export type HourAnalysis = Schemas["HourAnalysis"];
export type Suggestion = Schemas["Suggestion"];
export type ChangePlanRequest = Schemas["ChangePlanRequest"];
export type LearningSummary = Schemas["LearningSummary"];
export type OrderRecord = Schemas["OrderRecord"];
export type OrderRequest = Schemas["OrderRequest"];
export type Forecast = Schemas["Forecast"];
export type OrderCheck = Schemas["OrderCheck"];
export type Outlook = Schemas["Outlook"];
export type FinishDay = Schemas["FinishDay"];
export type Assumptions = Schemas["Assumptions"];
export type Estimate = Schemas["Estimate"];
export type OvertimeRequest = Schemas["OvertimeRequest"];
export type OvertimeYear = Schemas["OvertimeYear"];
export type SafeguardsReport = Schemas["SafeguardsReport"];
export type CalibrationRun = Schemas["CalibrationRun"];
export type ReliabilityBin = Schemas["ReliabilityBin"];
export type DemoState = Schemas["DemoState"];
