import { useEffect, useState } from 'react'
import { aboutApi } from '../../api/about'

/**
 * Aviso de transparencia (AI Act, art. 50): visible en todas las pantallas
 * desde la primera, no escondido en una página aparte.
 */
export function AiNotice() {
  const [model, setModel] = useState<string | null>(null)

  useEffect(() => {
    aboutApi
      .get()
      .then((info) => setModel(info.ai_model))
      .catch(() => setModel(null))
  }, [])

  return (
    <aside
      role="note"
      aria-label="Aviso sobre el uso de IA"
      className="mt-4 border border-line px-4 py-3 text-sm text-ink-soft"
    >
      <strong className="text-ink">Las correcciones las genera una IA</strong>
      {model ? <> (modelo {model})</> : null} y pueden contener errores. Úsalas como orientación, no como
      nota oficial. Proyecto personal, no afiliado a Trinity College London.
    </aside>
  )
}
