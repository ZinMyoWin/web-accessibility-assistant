"use client"

import { useEffect, useState } from "react"
import { Input } from "@/components/ui/input"
import { FieldRow } from "@/components/preferences/SectionCard"

interface NumberFieldProps {
  id: string
  label: string
  hint: string
  value: number
  min: number
  max: number
  onChange: (value: number) => void
}

/**
 * Number input that only passes on values the server accepts.
 *
 * While somebody types, the field can be empty for a moment. That text stays in
 * the field and is not saved. On leaving the field it becomes a valid number.
 */
export function NumberField({ id, label, hint, value, min, max, onChange }: NumberFieldProps) {
  const [text, setText] = useState(String(value))

  useEffect(() => setText(String(value)), [value])

  function handleChange(nextText: string) {
    setText(nextText)
    const next = Number(nextText)
    if (nextText.trim() && Number.isInteger(next) && next >= min && next <= max) onChange(next)
  }

  function handleBlur() {
    const typed = Number(text)
    const next = text.trim() && Number.isFinite(typed)
      ? Math.min(max, Math.max(min, Math.round(typed)))
      : value
    setText(String(next))
    if (next !== value) onChange(next)
  }

  return (
    <FieldRow label={label} htmlFor={id} hint={hint}>
      <Input
        type="number"
        id={id}
        value={text}
        min={min}
        max={max}
        className="h-11 bg-background text-sm"
        onChange={(event) => handleChange(event.target.value)}
        onBlur={handleBlur}
      />
    </FieldRow>
  )
}
