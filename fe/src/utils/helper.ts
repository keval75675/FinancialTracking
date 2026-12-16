import { formatDate } from "./format";

export const getDateRange = (period: string) => {
	const today = new Date();
	let start = today;
	let end = today;
	switch (period) {
		case "currentMonth": {
			start = new Date(today.getFullYear(), today.getMonth(), 1);
			end = new Date(today.getFullYear(), today.getMonth() + 1, 0);
			break;
		}

		case "previousMonth": {
			start = new Date(today.getFullYear(), today.getMonth() - 1, 1);
			end = new Date(today.getFullYear(), today.getMonth(), 0);
			break;
		}

		case "last3Months": {
			start = new Date(today.getFullYear(), today.getMonth() - 2, 1);
			end = today;
			break;
		}

		case "last6Months": {
			start = new Date(today.getFullYear(), today.getMonth() - 5, 1);
			end = today;
			break;
		}

		case "currentFY": {
			const fyYear = today.getMonth() >= 3 ? today.getFullYear() : today.getFullYear() - 1;

			return {
				fromDate: `${fyYear}-04-01`,
				toDate: `${fyYear + 1}-03-31`,
			};
		}

		case "previousFY": {
			const fyYear = today.getMonth() >= 3 ? today.getFullYear() - 1 : today.getFullYear() - 2;

			return {
				fromDate: `${fyYear}-04-01`,
				toDate: `${fyYear + 1}-03-31`,
			};
		}

		case "currentYear":
			return {
				fromDate: `${today.getFullYear()}-01-01`,
				toDate: `${today.getFullYear()}-12-31`,
			};

		case "previousYear":
			return {
				fromDate: `${today.getFullYear() - 1}-01-01`,
				toDate: `${today.getFullYear() - 1}-12-31`,
			};

		default:
			return {
				fromDate: "",
				toDate: "",
			};
	}
	return {
		fromDate: formatDate(start),
		toDate: formatDate(end),
	};
};

export const getPreviousDateRange = (period: string, fromDate: string, toDate: string) => {
	if (!fromDate || !toDate) return null;
	const currentPeriod = ["currentMonth", "last3Months", "last6Months", "currentFY", "currentYear"].includes(period);
	if (currentPeriod) {
		const today = formatDate(new Date());
		toDate = toDate > today ? today : toDate;
	}

	const shiftByMonths = (dateString: string, months: number) => {
		const [year, month, day] = dateString.split("-").map(Number);
		const targetMonth = new Date(Date.UTC(year, month - 1 + months, 1));
		const targetYear = targetMonth.getUTCFullYear();
		const targetMonthNumber = targetMonth.getUTCMonth();
		const lastDay = new Date(Date.UTC(targetYear, targetMonthNumber + 1, 0)).getUTCDate();

		return [targetYear, String(targetMonthNumber + 1).padStart(2, "0"), String(Math.min(day, lastDay)).padStart(2, "0")].join("-");
	};

	const monthShift: Record<string, number> = {
		currentMonth: -1,
		previousMonth: -1,
		currentFY: -12,
		previousFY: -12,
		currentYear: -12,
		previousYear: -12,
	};

	if (period === "previousMonth") {
		const [year, month] = fromDate.split("-").map(Number);
		const previousStart = new Date(Date.UTC(year, month - 2, 1));
		const previousEnd = new Date(Date.UTC(year, month - 1, 0));
		return {
			fromDate: previousStart.toISOString().slice(0, 10),
			toDate: previousEnd.toISOString().slice(0, 10),
		};
	}

	if (monthShift[period] !== undefined) {
		return {
			fromDate: shiftByMonths(fromDate, monthShift[period]),
			toDate: shiftByMonths(toDate, monthShift[period]),
		};
	}

	const start = Date.parse(`${fromDate}T00:00:00Z`);
	const end = Date.parse(`${toDate}T00:00:00Z`);
	if (!Number.isFinite(start) || !Number.isFinite(end) || start > end) return null;

	const previousEnd = new Date(start - 86400000);
	const previousStart = new Date(start - (Math.floor((end - start) / 86400000) + 1) * 86400000);
	return {
		fromDate: previousStart.toISOString().slice(0, 10),
		toDate: previousEnd.toISOString().slice(0, 10),
	};
};
