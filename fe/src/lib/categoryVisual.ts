import {
	ArrowDownLeft,
	ArrowUpRight,
	Banknote,
	BookOpen,
	Briefcase,
	Car,
	ChartPie,
	Gift,
	GraduationCap,
	HandCoins,
	HeartPulse,
	House,
	Landmark,
	LucideIcon,
	Percent,
	Plane,
	Receipt,
	ShieldCheck,
	ShoppingBag,
	ShoppingCart,
	Smartphone,
	Tv,
	Utensils,
	Zap,
	Fuel,
	Baby,
	Dumbbell,
	PawPrint,
	Shirt,
} from "lucide-react";
import type { ChartTone } from "../components/ui/tone";

/**
 * Icon + colour of a category, guessed from its name (categories have no icon of their own).
 * The same category always gets the same colour, so lists and charts stay consistent.
 */
const RULES: [RegExp, LucideIcon][] = [
	[/salary|payroll|wage|bonus/i, Briefcase],
	[/interest|dividend/i, Percent],
	[/refund|cashback|reward/i, Gift],
	[/grocer|supermarket|bigbasket|blinkit|zepto/i, ShoppingCart],
	[/food|dining|restaurant|swiggy|zomato|cafe|lunch|dinner|snack/i, Utensils],
	[/rent|house|home|housing|maintenance|society/i, House],
	[/fuel|petrol|diesel/i, Fuel],
	[/travel|flight|trip|holiday|vacation|hotel/i, Plane],
	[/transport|uber|ola|cab|taxi|car|bike|metro|commute|auto/i, Car],
	[/shop|amazon|flipkart|myntra|purchase/i, ShoppingBag],
	[/cloth|apparel|fashion/i, Shirt],
	[/electric|utilit|water|gas|power|bescom/i, Zap],
	[/mobile|phone|internet|broadband|recharge|wifi/i, Smartphone],
	[/netflix|prime|hotstar|subscription|ott|entertain|movie/i, Tv],
	[/health|medical|doctor|hospital|pharma|medicine/i, HeartPulse],
	[/insurance|lic|policy/i, ShieldCheck],
	[/invest|sip|mutual|stock|share|equity/i, ChartPie],
	[/loan|emi|debt/i, Landmark],
	[/lend|borrow/i, HandCoins],
	[/educat|school|college|tuition|course/i, GraduationCap],
	[/book/i, BookOpen],
	[/kid|child|baby/i, Baby],
	[/gym|fitness|sport/i, Dumbbell],
	[/pet/i, PawPrint],
	[/gift|donation|charity/i, Gift],
	[/tax|fee|bill|charges/i, Receipt],
	[/cash|atm|withdraw/i, Banknote],
];

const TONES: ChartTone[] = ["chart-1", "chart-2", "chart-3", "chart-4", "chart-5", "chart-6"];

const hash = (text: string) => {
	let h = 0;
	for (let i = 0; i < text.length; i++) h = (h * 31 + text.charCodeAt(i)) >>> 0;
	return h;
};

export interface CategoryVisual {
	icon: LucideIcon;
	tone: ChartTone;
}

/**
 * @param name category name (falls back to the description)
 * @param amount sign decides the fallback icon: money in / money out
 */
export function categoryVisual(name?: string | null, amount?: number | string | null, description?: string | null): CategoryVisual {
	const text = `${name || ""} ${description || ""}`.trim();
	const match = RULES.find(([pattern]) => pattern.test(name || "")) || RULES.find(([pattern]) => pattern.test(description || ""));
	const icon = match ? match[1] : Number(amount) > 0 ? ArrowDownLeft : ArrowUpRight;
	const key = (name || text || "other").toLowerCase();
	return { icon, tone: TONES[hash(key) % TONES.length] };
}

/** colour of a category in charts (same as its icon tile) */
export const categoryTone = (name?: string | null): ChartTone => TONES[hash((name || "other").toLowerCase()) % TONES.length];
