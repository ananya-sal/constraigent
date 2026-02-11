import { cn } from "@/lib/utils";

interface SelectProps extends React.SelectHTMLAttributes<HTMLSelectElement> {
  label?: string;
  options: { value: string; label: string }[];
  includeAll?: boolean;
}

export function Select({
  label,
  options,
  includeAll = true,
  className,
  ...props
}: SelectProps) {
  return (
    <div className="flex flex-col gap-1">
      {label && (
        <label className="text-xs font-medium text-gray-500">{label}</label>
      )}
      <select
        className={cn(
          "rounded-md border border-gray-300 bg-white px-2 py-1.5 text-sm text-gray-700",
          "focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500",
          className,
        )}
        {...props}
      >
        {includeAll && <option value="">All</option>}
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </div>
  );
}
