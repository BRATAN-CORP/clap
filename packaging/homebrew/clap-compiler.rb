# frozen_string_literal: true

# Homebrew packaging draft for the published PyPI source archive.
# This file has not been submitted to Homebrew/homebrew-core.
class ClapCompiler < Formula
  include Language::Python::Virtualenv

  desc "Zero-setup C/C++ compiler frontend"
  homepage "https://github.com/BRATAN-CORP/clap"
  url "https://files.pythonhosted.org/packages/f0/47/883f6adcff7afe02c7edcbc99f83b6ef99731847ca8685f946116bf547d2/clap_compiler-0.224.0.tar.gz"
  sha256 "262ff2c0df08d320989492c263497af558eef2caf40e38e5ca2c7ffb9d6f9ac2"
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
