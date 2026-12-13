import { useRef, useState, type ReactNode } from 'react'
import { ImagePlus, Trash2 } from 'lucide-react'
import { Input, Label } from '../ui/input'
import { Button } from '../ui/button'
import { AvatarResidente } from './AvatarResidente'

/**
 * Pós-QA E4.1 (D3) e identificação civil da E4.4: campos do cadastro do
 * residente, os mesmos ao criar e ao editar. A restrição alimentar fica à parte
 * das alergias (fonte oficial: Saúde > Alergias). Tudo opcional, menos nome e
 * nascimento: o RG pode vir depois sem travar a admissão.
 */
export interface CadastroResidente {
  nome: string
  data_nascimento: string
  sexo: string
  cpf: string
  cns: string
  rg: string
  nome_social: string
  apelido: string
  foto: string
  restricao_alimentar: string
  estado_civil: string
  naturalidade: string
  profissao: string
  cidade_origem: string
}

export const CADASTRO_VAZIO: CadastroResidente = {
  nome: '', data_nascimento: '', sexo: 'M', cpf: '', cns: '', rg: '', nome_social: '', apelido: '', foto: '',
  restricao_alimentar: '', estado_civil: '', naturalidade: '', profissao: '', cidade_origem: '',
}

export const ESTADOS_CIVIS: { valor: string; rotulo: string }[] = [
  { valor: 'solteiro', rotulo: 'Solteiro(a)' },
  { valor: 'casado', rotulo: 'Casado(a)' },
  { valor: 'uniao_estavel', rotulo: 'União estável' },
  { valor: 'separado', rotulo: 'Separado(a)' },
  { valor: 'divorciado', rotulo: 'Divorciado(a)' },
  { valor: 'viuvo', rotulo: 'Viúvo(a)' },
  { valor: 'nao_informado', rotulo: 'Não informado' },
]

export function rotuloEstadoCivil(valor?: string | null): string | null {
  return ESTADOS_CIVIS.find(e => e.valor === valor)?.rotulo ?? null
}

/** Preenche o formulário a partir do residente gravado (null vira campo vazio). */
export function cadastroDe(r: Partial<Record<keyof CadastroResidente, string | null | undefined>>): CadastroResidente {
  const form = { ...CADASTRO_VAZIO }
  for (const chave of Object.keys(CADASTRO_VAZIO) as (keyof CadastroResidente)[]) {
    const valor = r[chave]
    if (valor != null) form[chave] = String(valor)
  }
  return form
}

/** Corpo da API: sem campo vazio (o backend recusa estado civil vazio e ignora texto vazio). */
export function payloadCadastro(form: CadastroResidente): Record<string, string> {
  const corpo: Record<string, string> = {}
  for (const [chave, valor] of Object.entries(form)) {
    const limpo = chave === 'cpf' || chave === 'cns' ? valor.replace(/\D/g, '') : valor.trim()
    if (limpo) corpo[chave] = limpo
  }
  return corpo
}

const LADO_FOTO = 320

/** Reduz a foto no aparelho (JPEG de até 320 px) antes de enviar. */
export function reduzirFoto(arquivo: File): Promise<string> {
  return new Promise((resolve, reject) => {
    if (!/^image\/(jpeg|png|webp)$/.test(arquivo.type)) {
      reject(new Error('Escolha uma imagem JPG, PNG ou WebP.'))
      return
    }
    const leitor = new FileReader()
    leitor.onerror = () => reject(new Error('Não foi possível ler a imagem.'))
    leitor.onload = () => {
      const img = new Image()
      img.onerror = () => reject(new Error('Não foi possível abrir a imagem.'))
      img.onload = () => {
        const escala = Math.min(1, LADO_FOTO / Math.max(img.width, img.height))
        const canvas = document.createElement('canvas')
        canvas.width = Math.round(img.width * escala)
        canvas.height = Math.round(img.height * escala)
        const ctx = canvas.getContext('2d')
        if (!ctx) { reject(new Error('Não foi possível preparar a imagem.')); return }
        ctx.drawImage(img, 0, 0, canvas.width, canvas.height)
        resolve(canvas.toDataURL('image/jpeg', 0.85))
      }
      img.src = String(leitor.result)
    }
    leitor.readAsDataURL(arquivo)
  })
}

const SELECT = 'flex h-12 w-full rounded-lg border border-input bg-card px-3 text-[16px] text-foreground focus-visible:border-brand-strong focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-ring/40'

export function CamposCadastro({ form, onChange, prefixo = 'res', podeTirarFoto = true, depoisDoNome }: {
  form: CadastroResidente
  onChange: (form: CadastroResidente) => void
  prefixo?: string
  podeTirarFoto?: boolean
  /** UX-NAV-3b: o grau de dependência vem logo depois do nome, no cadastro novo. */
  depoisDoNome?: ReactNode
}) {
  const arquivo = useRef<HTMLInputElement>(null)
  const [erroFoto, setErroFoto] = useState('')
  const campo = (chave: keyof CadastroResidente) => ({
    id: `${prefixo}-${chave}`,
    value: form[chave],
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) => onChange({ ...form, [chave]: e.target.value }),
  })

  async function escolherFoto(e: React.ChangeEvent<HTMLInputElement>) {
    const escolhido = e.target.files?.[0]
    e.target.value = ''
    if (!escolhido) return
    setErroFoto('')
    try {
      onChange({ ...form, foto: await reduzirFoto(escolhido) })
    } catch (err) {
      setErroFoto(err instanceof Error ? err.message : 'Não foi possível usar esta imagem.')
    }
  }

  return (
    <div className="space-y-4">
      <div className="space-y-2">
        <Label htmlFor={`${prefixo}-nome`}>Nome completo</Label>
        <Input {...campo('nome')} placeholder="Nome completo *" required />
      </div>
      {depoisDoNome}
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="space-y-2">
          <Label htmlFor={`${prefixo}-nome_social`}>Nome social (opcional)</Label>
          <Input {...campo('nome_social')} maxLength={255} />
        </div>
        <div className="space-y-2">
          <Label htmlFor={`${prefixo}-apelido`}>Como gosta de ser chamado(a) (opcional)</Label>
          <Input {...campo('apelido')} maxLength={100} />
        </div>
      </div>
      <div className="grid grid-cols-2 gap-3">
        <div className="space-y-2">
          <Label htmlFor={`${prefixo}-nascimento`}>Nascimento</Label>
          <Input {...campo('data_nascimento')} id={`${prefixo}-nascimento`} type="date" required />
        </div>
        <div className="space-y-2">
          <Label htmlFor={`${prefixo}-sexo`}>Sexo</Label>
          <select {...campo('sexo')} className={SELECT}>
            <option value="M">Masculino</option>
            <option value="F">Feminino</option>
            <option value="Outro">Outro</option>
          </select>
        </div>
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="space-y-2">
          <Label htmlFor={`${prefixo}-cpf`}>CPF (opcional)</Label>
          <Input {...campo('cpf')} inputMode="numeric" placeholder="000.000.000-00" />
        </div>
        <div className="space-y-2">
          <Label htmlFor={`${prefixo}-rg`}>RG (opcional)</Label>
          <Input {...campo('rg')} maxLength={20} />
        </div>
        <div className="space-y-2">
          <Label htmlFor={`${prefixo}-cns`}>CNS (opcional)</Label>
          <Input {...campo('cns')} inputMode="numeric" placeholder="15 dígitos" />
        </div>
      </div>

      <div className="space-y-2">
        <span className="text-sm font-medium text-foreground">Foto (opcional)</span>
        <div className="flex items-center gap-3">
          <AvatarResidente nome={form.nome || 'Residente'} foto={form.foto || null} className="size-16 text-xl" />
          <input ref={arquivo} type="file" accept="image/jpeg,image/png,image/webp" className="sr-only"
            aria-label="Escolher foto" onChange={escolherFoto} />
          <Button type="button" variant="outline" onClick={() => arquivo.current?.click()}>
            <ImagePlus aria-hidden="true" /> {form.foto ? 'Trocar foto' : 'Escolher foto'}
          </Button>
          {form.foto && podeTirarFoto && (
            <Button type="button" variant="ghost" onClick={() => onChange({ ...form, foto: '' })} aria-label="Tirar a foto">
              <Trash2 aria-hidden="true" />
            </Button>
          )}
        </div>
        {erroFoto && <p role="alert" className="text-sm text-critico-texto">{erroFoto}</p>}
      </div>

      <div className="space-y-2">
        <Label htmlFor={`${prefixo}-restricao_alimentar`}>Restrição alimentar (opcional)</Label>
        <textarea {...campo('restricao_alimentar')} rows={2} maxLength={2000} placeholder="Ex.: dieta hipossódica, sem açúcar"
          className="w-full rounded-lg border border-input bg-card px-3 py-2 text-[16px] text-foreground focus-visible:border-brand-strong focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-ring/40" />
        <p className="text-xs text-muted-foreground">Alergias são registradas à parte, em Saúde, com substância, gravidade e reação.</p>
      </div>

      <div role="group" aria-labelledby={`${prefixo}-civil`} className="space-y-3">
        <p id={`${prefixo}-civil`} className="text-sm font-medium text-foreground">Identificação civil (opcional)</p>
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="space-y-2">
            <Label htmlFor={`${prefixo}-estado_civil`}>Estado civil</Label>
            <select {...campo('estado_civil')} className={SELECT}>
              <option value="">Não preenchido</option>
              {ESTADOS_CIVIS.map(e => <option key={e.valor} value={e.valor}>{e.rotulo}</option>)}
            </select>
          </div>
          <div className="space-y-2">
            <Label htmlFor={`${prefixo}-profissao`}>Profissão</Label>
            <Input {...campo('profissao')} maxLength={120} />
          </div>
          <div className="space-y-2">
            <Label htmlFor={`${prefixo}-naturalidade`}>Naturalidade</Label>
            <Input {...campo('naturalidade')} maxLength={120} placeholder="Cidade/UF onde nasceu" />
          </div>
          <div className="space-y-2">
            <Label htmlFor={`${prefixo}-cidade_origem`}>Cidade de origem</Label>
            <Input {...campo('cidade_origem')} maxLength={120} placeholder="Onde morava antes" />
          </div>
        </div>
      </div>
    </div>
  )
}
