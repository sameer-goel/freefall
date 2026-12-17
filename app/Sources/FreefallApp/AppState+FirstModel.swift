import Foundation
import FreefallClient
import FreefallCore
import SwiftUI

/// A fresh install starts on the benchmark's best model for the first
/// provider that works on this Mac (`ModelChoice.firstWorking`, picks from
/// model_picks.json): a saved key whose best model passed every safety check
/// (cheapest first), the ChatGPT plan, another saved key, a pulled Ollama
/// vision model, else the Demo model. An existing install keeps its model.
/// The app's default and the brain's are the same spec
/// (`ModelChoice.defaultSpec`). The disclosure always names the company of
/// the provider picked here before anything is sent: `connect()` waits for
/// consent to the current provider's recipients, and a pick that changes the
/// company asks again.
extension AppState {
    /// At launch, before the first connect: refine the pick made from saved
    /// keys with the slow checks (Codex sign-in, Ollama's list), then call
    /// `done` on the main queue. Does nothing to a provider the user chose,
    /// or to one no check could beat.
    func pickFirstModel(then done: @escaping () -> Void) {
        guard providerPickedForMe else { done(); return }
        let fromKeys = ModelChoice.firstWorking(keySaved: keyIsSaved, chatgpt: .unchecked, ollamaModels: [])
        applyFirstModel(fromKeys)
        guard ModelChoice.mayImprove(provider: provider) else { done(); return }
        // Both checks call back on the main queue; the pick runs after the second.
        var remaining = 2
        var pulled: [OllamaModel] = []
        let finish = { [weak self] in
            remaining -= 1
            guard remaining == 0, let self else { return }
            if self.providerPickedForMe {  // the user may have chosen meanwhile
                self.applyFirstModel(ModelChoice.firstWorking(keySaved: self.keyIsSaved, chatgpt: self.chatgptSignIn,
                                                              ollamaModels: pulled))
            }
            done()
        }
        checkCodexSignIn { finish() }
        listOllamaModels { models in
            pulled = models
            finish()
        }
    }

    /// Settings left by an install from before the first-model pick (which
    /// saved the provider only when it changed). Only a fresh install with
    /// none of them gets the pick.
    static func existingInstall(_ d: UserDefaults) -> Bool {
        d.bool(forKey: "onboarded") || ["model", "disclosureRecipients", "disclosureAccepted"].contains { d.object(forKey: $0) != nil }
    }

    func applyFirstModel(_ pick: (provider: String, model: String)) {
        guard pick.provider != provider || pick.model != model else { return }
        pickingFirstModel = true
        provider = pick.provider
        model = pick.model
        pickingFirstModel = false
        applyBrainSettings()  // before the consent this only stops a brain; never sends
    }

    /// Models pulled on this Mac, each with Ollama's own vision flag. Every
    /// request goes to loopback only, with no proxy and a 1 s limit. Any
    /// failure is "none pulled".
    ///
    /// GET <base>/models gives the names on the OpenAI-compatible API; Ollama's
    /// native /api/tags adds `capabilities`, which is how a pulled model with an
    /// unhelpful name (qwen3.5:9b) is known to see the screen.
    static func pulledOllamaModels(baseURL: String?, done: @escaping ([OllamaModel]) -> Void) {
        let base = (baseURL ?? "http://127.0.0.1:11434/v1").trimmingCharacters(in: CharacterSet(charactersIn: "/ "))
        guard let url = URL(string: base + "/models"), let host = url.host,
              ["127.0.0.1", "localhost", "::1"].contains(host.lowercased()) else {
            DispatchQueue.main.async { done([]) }
            return
        }
        let config = URLSessionConfiguration.ephemeral
        config.connectionProxyDictionary = [:]
        config.timeoutIntervalForRequest = 1
        config.timeoutIntervalForResource = 1
        let session = URLSession(configuration: config)
        let finish = { (models: [OllamaModel]) in
            session.finishTasksAndInvalidate()
            DispatchQueue.main.async { done(models) }
        }
        session.dataTask(with: url) { data, _, _ in
            let names = data.flatMap { ollamaModelNames($0) } ?? []
            guard let tags = tagsURL(for: base) else { finish(names.map { OllamaModel(name: $0) }); return }
            var request = URLRequest(url: tags)
            request.timeoutInterval = 1
            session.dataTask(with: request) { d, _, _ in
                let vision = d.flatMap { ollamaVisionModels($0) } ?? []
                finish(names.map { OllamaModel(name: $0, vision: vision.contains($0)) })
            }.resume()
        }.resume()
    }

    /// `http://127.0.0.1:11434/v1` -> `http://127.0.0.1:11434/api/tags`; nil when
    /// the base is not a loopback origin, so nothing is asked of another host.
    static func tagsURL(for base: String) -> URL? {
        guard var parts = URLComponents(string: base), let rawHost = parts.host,
              ["127.0.0.1", "localhost", "::1"].contains(rawHost.trimmingCharacters(in: CharacterSet(charactersIn: "[]")).lowercased()),
              ["http", "https"].contains(parts.scheme) else { return nil }
        if parts.path.lowercased().hasSuffix("/v1") { parts.path = String(parts.path.dropLast(3)) }
        parts.query = nil
        parts.fragment = nil
        parts.path += "/api/tags"
        return parts.url
    }

    /// `{"models": [{"name": "qwen3.5:9b", "capabilities": ["completion", "vision"]}]}`
    /// -> the names that can see the screen.
    static func ollamaVisionModels(_ data: Data) -> Set<String>? {
        guard let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let rows = obj["models"] as? [[String: Any]] else { return nil }
        var seen = Set<String>()
        for row in rows {
            guard let name = row["name"] as? String,
                  let caps = row["capabilities"] as? [String], caps.contains("vision") else { continue }
            seen.insert(name)
        }
        return seen
    }

    /// `{"data": [{"id": "qwen3-vl:4b-instruct"}, ...]}` -> the ids.
    static func ollamaModelNames(_ data: Data) -> [String]? {
        guard let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let rows = obj["data"] as? [[String: Any]] else { return nil }
        return rows.compactMap { $0["id"] as? String }
    }
}

/// The planner benchmark's picks for a provider, one line each: best
/// overall, best value and best local, with the numbers and why; or "not
/// measured yet". Settings > Models and onboarding's model page.
struct ModelPicksNote: View {
    let provider: String
    /// The model in use; a provider with no picks shows its measured result.
    var model: String?
    var picks: ModelPicks = .shared

    var lines: [String] {
        let p = BrainLaunch.provider(named: provider)
        guard !p.scripted, provider != "Local" || picks.providers["ollama"] != nil else { return [] }
        return picks.lines(vendor: p.vendor, providerName: p.name, model: model ?? p.defaultModel)
    }

    var body: some View {
        if !lines.isEmpty {
            VStack(alignment: .leading, spacing: 2) {
                ForEach(lines, id: \.self) { Text($0) }
            }
            .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            .accessibilityElement(children: .combine)
        }
    }
}
