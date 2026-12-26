cask "streamrecorder" do
  version "0.13.4"
  sha256 "01f00a0383e6908d7467087ad6ad6505491e7b9123db67177bb381cf1cf79a2e"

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
