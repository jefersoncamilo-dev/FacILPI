import { describe, it, expect } from 'vitest'
import { render, screen } from '@testing-library/react'
import { AvisoCorrecao, AvisoEstornado } from '../components/registro/EstornarRegistro'

describe('E2.7 (#387): estorno legível', () => {
  it('diz quem estornou', () => {
    render(<AvisoEstornado estornadoEm="x" motivo="Digitado errado" por="Enf. Carla" formatar={() => '06/11/2026 10:00'} />)
    expect(screen.getByText(/Estornado em 06\/11\/2026 10:00 por Enf\. Carla\. Motivo: Digitado errado/)).toBeInTheDocument()
  })

  it('o corretivo aponta o original', () => {
    render(<AvisoCorrecao quando="06/11/2026 10:00" />)
    expect(screen.getByText('Corrige o registro de 06/11/2026 10:00, que foi estornado.')).toBeInTheDocument()
  })
})
