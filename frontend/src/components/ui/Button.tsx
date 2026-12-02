import React from "react";
import { buttonClasses, type ButtonVariant } from "./buttonClasses";

export type ButtonProps = React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: ButtonVariant;
};

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ variant = "primary", type = "button", className, ...props }, ref) => (
    <button
      ref={ref}
      type={type}
      className={buttonClasses(variant, className)}
      {...props}
    />
  ),
);

Button.displayName = "Button";
