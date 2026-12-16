cask "streamrecorder" do
  version "0.11.2"
  sha256 "d063599e4acc4a4e86480ad8f51ce8c51d15573714f0de53acd1f3dcf3b91cd6"

  url "https://github.com/StreamRecorderApp/StreamRecorder/releases/download/#{version}/StreamRecorder-#{version}-macos-arm64.zip",
      verified: "github.com/StreamRecorderApp/StreamRecorder/"
  name "StreamRecorder"
  desc "Record live streams from Chaturbate, Stripchat, AmateurTV and CamSoda"
  homepage "https://streamrecorderapp.github.io/StreamRecorder/"

  # La app no está firmada con un certificado de Apple: Gatekeeper la bloquea al abrirla.
  depends_on arch: :arm64

  app "StreamRecorder.app"

  caveats <<~EOS
    StreamRecorder is not notarized yet. If macOS says it cannot be verified, run:
      xattr -dr com.apple.quarantine "#{appdir}/StreamRecorder.app"
  EOS

  livecheck do
    url :url
    strategy :github_latest
  end
end
