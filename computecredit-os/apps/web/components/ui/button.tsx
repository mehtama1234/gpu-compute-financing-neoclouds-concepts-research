import * as React from "react";
import { Slot } from "@radix-ui/react-slot";
import { cva } from "class-variance-authority";
const styles = cva("button sd-btn", {
  variants: {
    variant: {
      default: "primary sd-btn--primary",
      secondary: "secondary sd-btn--secondary",
    },
  },
  defaultVariants: { variant: "default" },
});
export function Button({
  asChild = false,
  variant = "default",
  className,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  asChild?: boolean;
  variant?: "default" | "secondary";
}) {
  const Component = asChild ? Slot : "button";
  return <Component {...props} className={`${styles({ variant })} ${className || ""}`.trim()} />;
}
