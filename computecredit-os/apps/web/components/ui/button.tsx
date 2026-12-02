import * as React from "react";
import { Slot } from "@radix-ui/react-slot";
import { cva } from "class-variance-authority";
const styles = cva("button", {
  variants: { variant: { default: "primary", secondary: "secondary" } },
  defaultVariants: { variant: "default" },
});
export function Button({
  asChild = false,
  variant = "default",
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  asChild?: boolean;
  variant?: "default" | "secondary";
}) {
  const Component = asChild ? Slot : "button";
  return <Component {...props} className={styles({ variant })} />;
}
