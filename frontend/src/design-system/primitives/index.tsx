import React from "react";

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "secondary" | "danger";
}

export function Button({
  variant = "primary",
  className = "",
  children,
  ...props
}: ButtonProps): React.JSX.Element {
  return (
    <button
      className={`ds-btn ds-btn-${variant} ${className}`.trim()}
      {...props}
    >
      {children}
    </button>
  );
}

export interface InputFieldProps extends React.InputHTMLAttributes<HTMLInputElement> {
  label: string;
  id: string;
}

export function InputField({ label, id, ...props }: InputFieldProps): React.JSX.Element {
  return (
    <div className="ds-field">
      <label htmlFor={id} className="ds-label">
        {label}
      </label>
      <input id={id} className="ds-input" {...props} />
    </div>
  );
}

export function Card({
  children,
  className = "",
}: {
  children: React.ReactNode;
  className?: string;
}): React.JSX.Element {
  return <section className={`ds-card ${className}`.trim()}>{children}</section>;
}

export function Badge({
  tone = "neutral",
  children,
}: {
  tone?: "live" | "demo" | "neutral";
  children: React.ReactNode;
}): React.JSX.Element {
  return <span className={`ds-badge ds-badge-${tone}`}>{children}</span>;
}
