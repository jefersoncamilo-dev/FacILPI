import { BrowserRouter, Routes, Route, Navigate } from 'react-router'
import { AuthProvider } from './context/AuthContext'
import { Layout } from './components/Layout'
import { PrivateRoute } from './components/PrivateRoute'
import { RotaComPermissao } from './components/RotaComPermissao'
import { Login } from './pages/Login'
import { PrimeiroAcesso } from './pages/PrimeiroAcesso'
import { Dashboard } from './pages/Dashboard'
import { Residentes } from './pages/Residentes'
import { ResidenteProntuario } from './pages/ResidenteProntuario'
import { MeuPlantao } from './pages/MeuPlantao'
import { SinaisVitais } from './pages/SinaisVitais'
import { Intercorrencias } from './pages/Intercorrencias'
import { Documentos } from './pages/Documentos'
import { Medicacao } from './pages/Medicacao'
import { Admissoes } from './pages/Admissoes'
import { Alertas } from './pages/Alertas'
import { Escala } from './pages/Escala'
import { AdmissaoDetalhe } from './pages/AdmissaoDetalhe'
import { QuartosLeitos } from './pages/QuartosLeitos'
import { Avaliacoes } from './pages/Avaliacoes'
import { PassagemPlantao } from './pages/PassagemPlantao'
import { HistoricoPassagens } from './pages/HistoricoPassagens'
import { RotinaIlpi } from './pages/RotinaIlpi'
import { Pais } from './pages/Pais'
import { PaisDetalhe } from './pages/PaisDetalhe'
import { Cuidados } from './pages/Cuidados'
import { ModuleHub } from './pages/ModuleHub'
import { PortalFamilia } from './pages/PortalFamilia'
import { Agenda, Estoque, Financeiro, Multidisciplinar, Pia } from './pages/Complementares'
import { Relatorios } from './pages/Relatorios'
import { Auditoria } from './pages/Auditoria'
import { Configuracoes } from './pages/Configuracoes'
import { ErrorBoundary } from './components/ui/states'
import { Equipe } from './pages/Equipe'
import { PlatformRoute } from './components/PlatformRoute'
import { PlatformLayout } from './components/PlatformLayout'
import { PlatformInstituicoes } from './pages/PlatformInstituicoes'
import { PlatformInstituicaoNova } from './pages/PlatformInstituicaoNova'
import { PlatformInstituicaoDetalhe } from './pages/PlatformInstituicaoDetalhe'

function Protected({ children }: { children: React.ReactNode }) {
  return <PrivateRoute><Layout>{children}</Layout></PrivateRoute>
}

/** Central FACILPI: experiência do operador da plataforma, separada da ILPI. */
function Platform({ children }: { children: React.ReactNode }) {
  return <PlatformRoute><PlatformLayout>{children}</PlatformLayout></PlatformRoute>
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <ErrorBoundary>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/primeiro-acesso" element={<PrivateRoute><PrimeiroAcesso /></PrivateRoute>} />
          <Route path="/platform" element={<Navigate to="/platform/instituicoes" replace />} />
          <Route path="/platform/instituicoes" element={<Platform><PlatformInstituicoes /></Platform>} />
          <Route path="/platform/instituicoes/nova" element={<Platform><PlatformInstituicaoNova /></Platform>} />
          <Route path="/platform/instituicoes/:id" element={<Platform><PlatformInstituicaoDetalhe /></Platform>} />
          <Route path="/portal" element={<PrivateRoute><PortalFamilia /></PrivateRoute>} />
          <Route path="/" element={<Protected><Dashboard /></Protected>} />
          <Route path="/plantao" element={<Protected><MeuPlantao /></Protected>} />
          <Route path="/residentes" element={<Protected><Residentes /></Protected>} />
          <Route path="/residentes/:id" element={<Protected><ResidenteProntuario /></Protected>} />
          <Route path="/residentes/:id/medicacao" element={<Protected><Medicacao /></Protected>} />
          <Route path="/admissoes" element={<Protected><Admissoes /></Protected>} />
          <Route path="/admissoes/:id" element={<Protected><AdmissaoDetalhe /></Protected>} />
          <Route path="/avaliacoes" element={<Protected><Avaliacoes /></Protected>} />
          <Route path="/plano" element={<Protected><Pais /></Protected>} />
          <Route path="/plano/:id" element={<Protected><PaisDetalhe /></Protected>} />
          <Route path="/cuidados" element={<Protected><Cuidados /></Protected>} />
          <Route path="/medicacao" element={<Protected><RotaComPermissao tela="/medicacao" nome="a Medicação"><Medicacao /></RotaComPermissao></Protected>} />
          <Route path="/sinais" element={<Protected><SinaisVitais /></Protected>} />
          <Route path="/intercorrencias" element={<Protected><Intercorrencias /></Protected>} />
          <Route path="/documentos" element={<Protected><Documentos /></Protected>} />
          <Route path="/passagem" element={<Protected><PassagemPlantao /></Protected>} />
          <Route path="/passagem/historico" element={<Protected><HistoricoPassagens /></Protected>} />
          <Route path="/rotina" element={<Protected><RotinaIlpi /></Protected>} />
          <Route path="/quartos" element={<Protected><QuartosLeitos /></Protected>} />
          <Route path="/equipe" element={<Protected><Equipe /></Protected>} />
          <Route path="/alertas" element={<Protected><Alertas /></Protected>} />
          <Route path="/escala" element={<Protected><Escala /></Protected>} />
          <Route path="/agenda" element={<Protected><Agenda /></Protected>} />
          <Route path="/multidisciplinar/:area" element={<Protected><Multidisciplinar /></Protected>} />
          <Route path="/pia" element={<Protected><RotaComPermissao tela="/pia" nome="o PIA"><Pia /></RotaComPermissao></Protected>} />
          <Route path="/estoque" element={<Protected><Estoque /></Protected>} />
          <Route path="/financeiro" element={<Protected><Financeiro /></Protected>} />
          <Route path="/relatorios" element={<Protected><Relatorios /></Protected>} />
          <Route path="/auditoria" element={<Protected><Auditoria /></Protected>} />
          <Route path="/configuracoes" element={<Protected><Configuracoes /></Protected>} />
          {/* UX-00C: página-hub de cada módulo (slug inválido volta ao Início). */}
          <Route path="/modulos/:modulo" element={<Protected><ModuleHub /></Protected>} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
        </ErrorBoundary>
      </BrowserRouter>
    </AuthProvider>
  )
}
