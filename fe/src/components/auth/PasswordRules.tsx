import { Check, Circle } from "lucide-react";
import { cn } from "../../lib/cn";
import { checkPassword } from "../../lib/password";

/** The password rules as a checklist that ticks while the user types (sign up, change password). */
export function PasswordRules({ password, className }: { password: string; className?: string }) {
	return (
		<ul
			aria-label='Password rules'
			className={cn("grid grid-cols-1 gap-1.5 text-[13px] sm:grid-cols-2", className)}
		>
			{checkPassword(password).map((rule) => {
				const met = password !== "" && rule.ok;
				return (
					<li
						key={rule.key}
						data-met={met}
						className={cn("flex items-center gap-2", met ? "text-success" : "text-muted")}
					>
						{met ? (
							<Check
								size={14}
								aria-hidden
							/>
						) : (
							<Circle
								size={12}
								aria-hidden
							/>
						)}
						{rule.label}
						<span className='sr-only'>{met ? "(done)" : "(missing)"}</span>
					</li>
				);
			})}
		</ul>
	);
}

export default PasswordRules;
