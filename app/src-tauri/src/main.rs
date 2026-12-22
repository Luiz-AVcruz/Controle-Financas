use serde_json::{json, Value};
use std::{
    fs,
    io::{Read, Write},
    path::{Path, PathBuf},
    process::{Command, Stdio},
    sync::{Arc, Condvar, Mutex},
};
use tauri::{Manager, State, WindowEvent};
use tempfile::{NamedTempFile, TempDir};

struct Ofx {
    pasta: TempDir,
    arquivo: PathBuf,
}

struct Draft {
    token: String,
    lote: Value,
    ofx: Option<Arc<Ofx>>,
    revisao: Value,
}

struct Inner {
    root: PathBuf,
    draft: Option<Draft>,
    ofx: Option<Arc<Ofx>>,
}

#[derive(Clone)]
struct Shared {
    lock: Arc<Mutex<Inner>>,
    active: Arc<(Mutex<usize>, Condvar)>,
    dados: PathBuf,
    raiz_inicial: PathBuf,
    config: Option<PathBuf>,
    backups: PathBuf,
    bridge: PathBuf,
}

// A queued or running write keeps the application alive until the child exits.
struct Active(Arc<(Mutex<usize>, Condvar)>);
impl Active {
    fn enter(gate: Arc<(Mutex<usize>, Condvar)>) -> Result<Self, String> {
        *gate.0.lock().map_err(|_| "Operação indisponível")? += 1;
        Ok(Self(gate))
    }
}
impl Drop for Active {
    fn drop(&mut self) {
        if let Ok(mut count) = self.0 .0.lock() {
            *count -= 1;
            self.0 .1.notify_all();
        }
    }
}

// The child is owned and waited for while holding the lock: all app operations are
// ordered, and closing the window waits for an in-flight write to finish.
fn call(
    bridge: &Path,
    root: &Path,
    backups: &Path,
    action: &str,
    data: Value,
) -> Result<Value, String> {
    if !bridge.is_file() {
        return Err("Os arquivos do núcleo financeiro não foram encontrados.".into());
    }
    let mut child = Command::new("python3")
        .arg("-B")
        .arg(bridge)
        .arg("--raiz")
        .arg(root)
        .arg("--backups")
        .arg(backups)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|_| "Não foi possível iniciar o núcleo financeiro.".to_string())?;
    let payload = serde_json::to_vec(&json!({"acao": action, "dados": data}))
        .map_err(|_| "Pedido inválido".to_string())?;
    child
        .stdin
        .take()
        .ok_or("Entrada do núcleo indisponível")?
        .write_all(&payload)
        .map_err(|_| "Falha ao enviar pedido ao núcleo")?;
    let output = child
        .wait_with_output()
        .map_err(|_| "Falha ao aguardar o núcleo")?;
    let value: Value = serde_json::from_slice(&output.stdout)
        .map_err(|_| "Resposta inválida do núcleo financeiro")?;
    if value.get("ok").and_then(Value::as_bool) != Some(true) {
        return Err(value
            .get("erro")
            .and_then(Value::as_str)
            .unwrap_or("Falha no núcleo financeiro")
            .to_string());
    }
    if !output.status.success() {
        return Err("O núcleo financeiro terminou com erro".into());
    }
    value
        .get("resultado")
        .cloned()
        .ok_or("Resposta incompleta do núcleo".into())
}

#[tauri::command]
async fn consultar(
    state: State<'_, Shared>,
    mes: String,
    inicio_horizonte: Option<String>,
    mes_servicos: Option<String>,
) -> Result<Value, String> {
    let state = state.inner().clone();
    tauri::async_runtime::spawn_blocking(move || {
        let guard = state.lock.lock().map_err(|_| "Operação indisponível")?;
        call(
            &state.bridge,
            &guard.root,
            &state.backups,
            "consultar",
            json!({"mes": mes, "inicio_horizonte": inicio_horizonte, "mes_servicos": mes_servicos}),
        )
    })
    .await
    .map_err(|_| "Falha ao consultar")?
}

#[tauri::command]
async fn planejamento(state: State<'_, Shared>, pedido: Value) -> Result<Value, String> {
    let state = state.inner().clone();
    let active = Active::enter(state.active.clone())?;
    tauri::async_runtime::spawn_blocking(move || {
        let _active = active;
        let guard = state.lock.lock().map_err(|_| "Operação indisponível")?;
        call(
            &state.bridge,
            &guard.root,
            &state.backups,
            "planejamento",
            pedido,
        )
    })
    .await
    .map_err(|_| "Falha ao abrir o planejamento")?
}

fn guardar_previa(
    guard: &mut Inner,
    response: Value,
    ofx: Option<Arc<Ofx>>,
) -> Result<Value, String> {
    let lote = response.get("lote").cloned().ok_or("Prévia sem lote")?;
    let token = uuid::Uuid::new_v4().to_string();
    guard.draft = Some(Draft {
        token: token.clone(),
        lote,
        ofx,
        revisao: response["revisao"].clone(),
    });
    Ok(
        json!({"token":token,"previa":response["previa"],"resumo":response["resumo"],"avisos":response["avisos"]}),
    )
}

#[tauri::command]
async fn preparar(state: State<'_, Shared>, pedido: Value) -> Result<Value, String> {
    let state = state.inner().clone();
    tauri::async_runtime::spawn_blocking(move || {
        let mut guard = state.lock.lock().map_err(|_| "Operação indisponível")?;
        let response = call(
            &state.bridge,
            &guard.root,
            &state.backups,
            "preparar",
            pedido,
        )?;
        guardar_previa(&mut guard, response, None)
    })
    .await
    .map_err(|_| "Falha ao preparar")?
}

#[tauri::command]
async fn aplicar(state: State<'_, Shared>, token: String) -> Result<Value, String> {
    let state = state.inner().clone();
    let active = Active::enter(state.active.clone())?;
    tauri::async_runtime::spawn_blocking(move || {
        let _active = active;
        let mut guard = state.lock.lock().map_err(|_| "Operação indisponível")?;
        let draft = guard
            .draft
            .as_ref()
            .filter(|d| d.token == token)
            .ok_or("Prévia expirada. Revise novamente.")?;
        let mut dados = json!({"lote":draft.lote,"revisao":draft.revisao});
        if let Some(ofx) = &draft.ofx {
            dados["pasta"] = json!(ofx.pasta.path());
        }
        let resultado = call(&state.bridge, &guard.root, &state.backups, "aplicar", dados)?;
        if let Some(draft) = &mut guard.draft {
            // Repetir o token usa a idempotência do lote; o documento já está na base.
            draft.ofx = None;
        }
        Ok(resultado)
    })
    .await
    .map_err(|_| "Falha ao aplicar")?
}

#[cfg(target_os = "linux")]
fn escolher_arquivo(
    janela: tauri::WebviewWindow,
    titulo: &str,
    filtro: &str,
) -> Result<Option<PathBuf>, String> {
    use gtk::prelude::*;
    let (envio, resposta) = std::sync::mpsc::channel();
    let (titulo, filtro) = (titulo.to_owned(), filtro.to_owned());
    let parent = janela.clone();
    janela
        .run_on_main_thread(move || {
            let parent = parent.gtk_window().ok();
            let dialog = gtk::FileChooserNative::new(
                Some(&titulo),
                parent.as_ref(),
                gtk::FileChooserAction::Open,
                Some("Abrir"),
                Some("Cancelar"),
            );
            let files = gtk::FileFilter::new();
            files.set_name(Some(if filtro.ends_with(".gz") {
                "Backups do Finanças (.tar.gz)"
            } else {
                "Arquivos OFX (.ofx)"
            }));
            files.add_pattern(&filtro);
            dialog.add_filter(files);
            let chosen = if dialog.run() == gtk::ResponseType::Accept {
                dialog.filename()
            } else {
                None
            };
            let _ = envio.send(chosen);
        })
        .map_err(|e| e.to_string())?;
    resposta.recv().map_err(|e| e.to_string())
}

#[cfg(not(target_os = "linux"))]
fn escolher_arquivo(_: tauri::WebviewWindow, _: &str, _: &str) -> Result<Option<PathBuf>, String> {
    Err("Seletor de arquivo indisponível nesta plataforma.".into())
}

#[tauri::command]
async fn importar_ofx(
    state: State<'_, Shared>,
    janela: tauri::WebviewWindow,
    acao: String,
    pedido: Value,
) -> Result<Value, String> {
    let state = state.inner().clone();
    tauri::async_runtime::spawn_blocking(move || {
        let selecionado = if matches!(acao.as_str(), "escolher" | "extrato") {
            let titulo = if acao == "extrato" {
                "Escolher extrato OFX"
            } else {
                "Escolher fatura OFX"
            };
            let Some(arquivo) = escolher_arquivo(janela, titulo, "*.[oO][fF][xX]")? else {
                return Ok(json!({"cancelado":true}));
            };
            let nome = arquivo
                .file_name()
                .and_then(|n| n.to_str())
                .ok_or("Nome de arquivo inválido")?;
            let pasta = tempfile::tempdir().map_err(|e| e.to_string())?;
            let copia = pasta.path().join(nome);
            if !arquivo.is_file() {
                return Err("Escolha um arquivo OFX local.".into());
            }
            let mut entrada = fs::File::open(arquivo).map_err(|e| e.to_string())?;
            let limite = 16 * 1024 * 1024;
            let mut saida = fs::File::create(&copia).map_err(|e| e.to_string())?;
            let tamanho =
                std::io::copy(&mut Read::by_ref(&mut entrada).take(limite + 1), &mut saida)
                    .map_err(|e| e.to_string())?;
            if tamanho > limite {
                return Err("O OFX excede 16 MiB.".into());
            }
            Some(Arc::new(Ofx {
                pasta,
                arquivo: copia,
            }))
        } else {
            None
        };
        let mut guard = state.lock.lock().map_err(|_| "Operação indisponível")?;
        if acao == "cancelar" {
            guard.ofx = None;
            return Ok(json!({}));
        }
        let ofx = selecionado
            .or_else(|| guard.ofx.clone())
            .ok_or("Escolha um arquivo OFX.")?;
        let result = match acao.as_str() {
            "escolher" | "reler" => call(
                &state.bridge,
                &guard.root,
                &state.backups,
                "ler_ofx",
                json!({"arquivo":ofx.arquivo,"vencimento":pedido["vencimento"]}),
            ),
            "extrato" => call(
                &state.bridge,
                &guard.root,
                &state.backups,
                "ler_extrato",
                json!({"arquivo":ofx.arquivo}),
            ),
            "preparar" | "preparar_extrato" => {
                let comando = if acao == "preparar" {
                    "preparar_ofx"
                } else {
                    "preparar_extrato"
                };
                let response = call(
                    &state.bridge,
                    &guard.root,
                    &state.backups,
                    comando,
                    json!({"arquivo":ofx.arquivo,"pedido":pedido}),
                )?;
                return guardar_previa(&mut guard, response, Some(ofx));
            }
            _ => Err("Ação de importação desconhecida.".into()),
        }?;
        // Uma leitura inválida não deve substituir o arquivo ainda em revisão.
        guard.ofx = Some(ofx);
        Ok(result)
    })
    .await
    .map_err(|_| "Falha na importação")?
}

fn bases_locais(state: &Shared) -> Vec<(String, PathBuf)> {
    let mut bases = Vec::new();
    if state.raiz_inicial.join("dados/financas.sqlite").is_file() {
        bases.push(("inicial".into(), state.raiz_inicial.clone()));
    }
    if let Ok(pasta) = fs::read_dir(state.dados.join("recuperadas")) {
        for entrada in pasta.flatten() {
            let id = entrada.file_name().to_string_lossy().into_owned();
            if uuid::Uuid::parse_str(&id).is_ok()
                && entrada.file_type().is_ok_and(|tipo| tipo.is_dir())
                && entrada.path().join("dados/financas.sqlite").is_file()
            {
                bases.push((id, entrada.path()));
            }
        }
    }
    bases.sort_by(|a, b| a.0.cmp(&b.0));
    bases
}

#[tauri::command]
async fn dados(
    state: State<'_, Shared>,
    janela: tauri::WebviewWindow,
    acao: String,
    base: Option<String>,
) -> Result<Value, String> {
    let state = state.inner().clone();
    tauri::async_runtime::spawn_blocking(move || {
        let arquivo = if acao == "restaurar" {
            let Some(caminho) = escolher_arquivo(janela,"Escolher backup do Finanças","*.tar.gz")? else { return Ok(json!({"cancelado":true})); };
            Some(caminho)
        } else { None };
        let _active = Active::enter(state.active.clone())?;
        let mut guard = state.lock.lock().map_err(|_| "Operação indisponível")?;
        match acao.as_str() {
            "historico" => call(&state.bridge, &guard.root, &state.backups, "historico", json!({})),
            "local" => Ok(json!({"raiz":guard.root,"backups":state.backups,"base_existe":guard.root.join("dados/financas.sqlite").exists(),
                "bases":bases_locais(&state).into_iter().filter(|(_, raiz)| raiz != &guard.root)
                    .map(|(id, raiz)| json!({"id":id,"raiz":raiz})).collect::<Vec<_>>()})),
            "iniciar" | "backup" => call(&state.bridge, &guard.root, &state.backups, &acao, json!({})),
            "restaurar" => {
                let destino = state.dados.join("recuperadas").join(uuid::Uuid::new_v4().to_string());
                let result = call(&state.bridge, &guard.root, &state.backups, "restaurar",
                    json!({"arquivo":arquivo,"destino":destino}))?;
                Ok(result)
            }
            "abrir" => {
                let root = bases_locais(&state).into_iter().find(|(id, _)| Some(id)==base.as_ref())
                    .map(|(_, raiz)| raiz).ok_or("A base escolhida está indisponível.")?;
                let result = call(&state.bridge, &root, &state.backups, "consultar", json!({}))?;
                if result["base_ausente"] == true { return Err("A base recuperada está ausente.".into()); }
                if let Some(config) = &state.config {
                    let pasta = config.parent().ok_or("Pasta de preferências indisponível")?;
                    fs::create_dir_all(pasta).map_err(|e| e.to_string())?;
                    let mut temp = NamedTempFile::new_in(pasta).map_err(|e| e.to_string())?;
                    serde_json::to_writer(&mut temp, &root).map_err(|e| e.to_string())?;
                    temp.as_file().sync_all().map_err(|e| e.to_string())?;
                    temp.persist(config).map_err(|e| e.to_string())?;
                }
                guard.root = root;
                guard.draft = None;
                guard.ofx = None;
                Ok(json!({}))
            }
            _ => Err("Ação de dados desconhecida.".into()),
        }
    }).await.map_err(|_| "Falha ao acessar os dados")?
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _, _| {
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.unminimize();
                let _ = window.show();
                let _ = window.set_focus();
            }
        }))
        .setup(|app| {
            let dados = app.path().app_data_dir()?;
            let config = app.path().app_config_dir()?.join("base-ativa.json");
            let arg = |nome| {
                std::env::args_os()
                    .skip_while(|x| x != nome)
                    .nth(1)
                    .map(PathBuf::from)
            };
            let explicita = arg("--raiz");
            let raiz_inicial = explicita
                .clone()
                .or_else(|| arg("--raiz-inicial"))
                .unwrap_or_else(|| dados.join("base"));
            let config = explicita.is_none().then_some(config);
            let root = config
                .as_ref()
                .and_then(|pasta| fs::read(pasta).ok())
                .and_then(|conteudo| serde_json::from_slice(&conteudo).ok())
                .unwrap_or_else(|| raiz_inicial.clone());
            let backups =
                arg("--backups").unwrap_or(app.path().home_dir()?.join("Misc/Backups/Finanças"));
            let bridge = app.path().resource_dir()?.join("python/app_bridge.py");
            #[cfg(debug_assertions)]
            let bridge = {
                // Cargo copies resources next to the binary even with CARGO_TARGET_DIR set.
                let local = std::env::current_exe()?
                    .with_file_name("python")
                    .join("app_bridge.py");
                if local.is_file() {
                    local
                } else {
                    bridge
                }
            };
            app.manage(Shared {
                lock: Arc::new(Mutex::new(Inner {
                    root,
                    draft: None,
                    ofx: None,
                })),
                active: Arc::new((Mutex::new(0), Condvar::new())),
                dados,
                raiz_inicial,
                config,
                backups,
                bridge,
            });
            Ok(())
        })
        .on_window_event(|window, event| {
            if matches!(event, WindowEvent::CloseRequested { .. }) {
                let state = window.state::<Shared>();
                let (lock, condition) = &*state.active;
                if let Ok(mut pending) = lock.lock() {
                    while *pending > 0 {
                        match condition.wait(pending) {
                            Ok(next) => pending = next,
                            Err(_) => break,
                        }
                    }
                };
            }
        })
        .invoke_handler(tauri::generate_handler![
            consultar,
            planejamento,
            preparar,
            aplicar,
            importar_ofx,
            dados
        ])
        .run(tauri::generate_context!())
        .expect("Falha ao iniciar aplicativo");
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;
    #[test]
    fn ponte_cria_base_vazia_e_recupera_outro_diretorio() {
        let bridge = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../app_bridge.py");
        let tmp = tempfile::tempdir().unwrap();
        let root = tmp.path().join("base");
        let backups = tmp.path().join("backups");
        let consultar =
            |raiz: &Path| call(&bridge, raiz, &backups, "consultar", json!({})).unwrap();
        assert_eq!(consultar(&root)["base_ausente"], true);
        assert!(!root.exists());
        assert_eq!(
            call(&bridge, &root, &backups, "iniciar", json!({})).unwrap()["iniciada"],
            true
        );
        let planejamento = call(
            &bridge,
            &root,
            &backups,
            "planejamento",
            json!({"acao":"listar"}),
        )
        .unwrap();
        assert_eq!(planejamento["cenarios"], json!([]));
        let antes = consultar(&root);
        let cenario = json!({"nome":"Teste isolado","inicio":antes["mes_selecionado"],
                             "alteracoes":[],"adicoes":[]});
        let previa = call(
            &bridge,
            &root,
            &backups,
            "planejamento",
            json!({"acao":"simular","cenario":cenario}),
        )
        .unwrap();
        assert_eq!(previa["meses"].as_array().unwrap().len(), 12);
        assert_eq!(previa["acumulado"]["diferenca"]["pessoal"], 0);
        let backup = call(&bridge, &root, &backups, "backup", json!({})).unwrap();
        let copia = tmp.path().join("recuperada");
        let pedido = json!({"arquivo":backup["arquivo"],"destino":copia});
        assert_eq!(
            call(&bridge, &root, &backups, "restaurar", pedido.clone()).unwrap()["base_presente"],
            true
        );
        assert!(call(&bridge, &root, &backups, "restaurar", pedido).is_err());
        assert_eq!(antes, consultar(&copia));
        assert_eq!(antes, consultar(&root));
    }

    #[test]
    fn ponte_real_consulta_e_liquida_em_base_isolada() {
        let repo = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("../..")
            .canonicalize()
            .unwrap();
        let tmp =
            std::env::temp_dir().join(format!("financas-tauri-test-{}", uuid::Uuid::new_v4()));
        let root = tmp.join("base");
        let backup = tmp.join("backups");
        fs::create_dir_all(&root).unwrap();
        let init = r#"import sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from nucleo import Base
b=Base(Path(sys.argv[2]),Path(sys.argv[3]));b.iniciar()
f={'id':'fonte','tipo':'fonte','dados':{'natureza':'declaracao','data':'2026-11-15','texto':'dados ficticios'}}
a={'id':'acerto','tipo':'acerto','dados':{'descricao':'Divida teste','pessoa':'Pessoa teste','valor_centavos':3600,'moeda':'BRL','sentido':'a_receber','situacao':'pendente','origens':[{'fonte':'fonte','localizador':'declaracao teste'}]}}
b.aplicar({'id':'inicial','registros':[f,a]})
"#;
        let status = Command::new("python3")
            .arg("-c")
            .arg(init)
            .arg(&repo)
            .arg(&root)
            .arg(&backup)
            .status()
            .unwrap();
        assert!(status.success());
        let bridge = repo.join("app_bridge.py");
        let initial = call(
            &bridge,
            &root,
            &backup,
            "consultar",
            json!({"mes":"2026-12"}),
        )
        .unwrap();
        assert_eq!(initial["acertos"]["registros"][0]["valor_centavos"], 3600);
        let preview=call(&bridge,&root,&backup,"preparar",json!({"operacao":"liquidar","id":"acerto","versao":1,"data":"2026-11-16","valor_centavos":1000,"motivo":"teste isolado"})).unwrap();
        let lot = preview["lote"].clone();
        assert_eq!(
            call(&bridge, &root, &backup, "aplicar", json!({"lote":lot})).unwrap()["aplicado"],
            true
        );
        assert_eq!(
            call(&bridge, &root, &backup, "aplicar", json!({"lote":lot})).unwrap()["reaplicado"],
            false
        );
        let result = call(
            &bridge,
            &root,
            &backup,
            "consultar",
            json!({"mes":"2026-12"}),
        )
        .unwrap();
        assert_eq!(result["acertos"]["registros"][0]["restante_centavos"], 2600);
        fs::remove_dir_all(tmp).unwrap();
    }
}
