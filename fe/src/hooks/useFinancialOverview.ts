import { financialOverviewService } from "../services/financialOverviewService";
import useLazyData from "./useLazyData";

/** Overview tab - net worth, cash flow, attention, upcoming (as of today). */
export default function useFinancialOverview(enabled: boolean = true) {
	return useLazyData(financialOverviewService.getOverview, "Failed to load the overview", enabled);
}
