# frozen_string_literal: true

# Homebrew packaging draft for the published PyPI source archive.
# This file has not been submitted to Homebrew/homebrew-core.
class ClapCompiler < Formula
  include Language::Python::Virtualenv

  desc "Zero-setup C/C++ compiler frontend"
  homepage "https://github.com/BRATAN-CORP/clap"
  url "https://files.pythonhosted.org/packages/fa/c1/120adf082e402f4e690e984b6b07abf89e45632e02ab02fd76a69747167e/clap_compiler-0.208.0.tar.gz"
  sha256 "10b33a527d31417396f0f5c38b2c2556182822aa4e356ec13d73fb00dcaa23d9"
  license "MIT"

  depends_on "cmake"
  depends_on "ninja"
  depends_on "python@3.13"

  def install
    virtualenv_install_with_resources
  end

  test do
    assert_match "clap #{version}", shell_output("#{bin}/clap --version")
    output = shell_output("#{bin}/clap completion bash")
    assert_match "bash completion for clap", output
  end
end
