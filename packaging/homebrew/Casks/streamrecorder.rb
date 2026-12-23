cask "streamrecorder" do
  version "0.12.2"
  sha256 "92f45694804874c8dabb2a522c29e8b2b015d7e6ea967d0d78dd68e2cb0d7e39"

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
