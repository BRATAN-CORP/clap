# frozen_string_literal: true

# Homebrew packaging draft for the published PyPI source archive.
# This file has not been submitted to Homebrew/homebrew-core.
class ClapCompiler < Formula
  include Language::Python::Virtualenv

  desc "Zero-setup C/C++ compiler frontend"
  homepage "https://github.com/BRATAN-CORP/clap"
  url "https://files.pythonhosted.org/packages/01/6c/bfcfa2d7a1e8f86871b99bee68f51fc24383ffb6e91887b5d2498a2e22f9/clap_compiler-0.162.0.tar.gz"
  sha256 "bad46f483c6db03981168327f53f1ae0beef652824899cad123f0b4d78f78153"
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
